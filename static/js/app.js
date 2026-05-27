// Config — change API_BASE for cross-origin or packaged builds
const API_BASE = (window.APP_CONFIG && window.APP_CONFIG.API_BASE) || '';

function escapeHtml(value) {
    return String(value ?? '').replace(/[&<>"']/g, ch => ({
        '&': '&amp;',
        '<': '&lt;',
        '>': '&gt;',
        '"': '&quot;',
        "'": '&#39;',
    }[ch]));
}

function safePercent(value) {
    const n = Number(value);
    if (!Number.isFinite(n)) return 0;
    return Math.max(0, Math.min(100, n));
}

async function apiFetch(url, options = {}) {
    const response = await fetch(API_BASE + url, options);
    if (!response.ok) {
        let message = `${response.status} ${response.statusText}`;
        try {
            const data = await response.json();
            message = data.error || data.detail || message;
        } catch (e) {
            try { message = await response.text() || message; } catch (_) {}
        }
        throw new Error(message);
    }
    return response;
}

// ========== Toast & Confirm ==========

function _getToastContainer() {
    let c = document.querySelector('.toast-container');
    if (!c) {
        c = document.createElement('div');
        c.className = 'toast-container';
        document.body.appendChild(c);
    }
    return c;
}

function showToast(msg, type = 'info', duration = 3000) {
    const c = _getToastContainer();
    const el = document.createElement('div');
    el.className = `toast ${type}`;
    el.textContent = msg;
    c.appendChild(el);
    setTimeout(() => {
        el.classList.add('fade-out');
        el.addEventListener('animationend', () => el.remove());
    }, duration);
}

function showConfirm(msg) {
    return new Promise(resolve => {
        const overlay = document.createElement('div');
        overlay.className = 'confirm-overlay';
        overlay.innerHTML = `
            <div class="confirm-box">
                <div class="confirm-msg">${escapeHtml(msg)}</div>
                <div class="confirm-actions">
                    <button class="secondary-btn" id="confirm-cancel">取消</button>
                    <button class="primary-btn" id="confirm-ok">确定</button>
                </div>
            </div>
        `;
        document.body.appendChild(overlay);
        overlay.querySelector('#confirm-ok').onclick = () => { overlay.remove(); resolve(true); };
        overlay.querySelector('#confirm-cancel').onclick = () => { overlay.remove(); resolve(false); };
        overlay.addEventListener('click', e => { if (e.target === overlay) { overlay.remove(); resolve(false); } });
    });
}

// State
let currentCharacter = null;
let isStreaming = false;
let userScrolledUp = false;

// Sound Manager
const SoundManager = {
    audioCtx: null,
    enabled: true,
    volume: 0.3,
    sounds: {},

    init() {
        try {
            this.audioCtx = new (window.AudioContext || window.webkitAudioContext)();
        } catch (e) {
            console.warn('Web Audio API not supported');
        }
    },

    ensureInit() {
        if (!this.audioCtx) this.init();
        if (this.audioCtx && this.audioCtx.state === 'suspended') {
            this.audioCtx.resume();
        }
    },

    // Generate simple sounds programmatically (no external files needed)
    playTone(frequency, duration, type = 'sine') {
        if (!this.enabled || !this.audioCtx) return;
        try {
            const oscillator = this.audioCtx.createOscillator();
            const gainNode = this.audioCtx.createGain();
            oscillator.connect(gainNode);
            gainNode.connect(this.audioCtx.destination);
            oscillator.type = type;
            oscillator.frequency.value = frequency;
            gainNode.gain.setValueAtTime(this.volume * 0.3, this.audioCtx.currentTime);
            gainNode.gain.exponentialRampToValueAtTime(0.001, this.audioCtx.currentTime + duration);
            oscillator.start();
            oscillator.stop(this.audioCtx.currentTime + duration);
        } catch (e) { /* ignore audio errors */ }
    },

    play(name) {
        this.ensureInit();
        switch (name) {
            case 'dice': this.playTone(800, 0.1, 'square'); setTimeout(() => this.playTone(600, 0.1, 'square'), 100); break;
            case 'success': this.playTone(523, 0.15); setTimeout(() => this.playTone(659, 0.15), 150); setTimeout(() => this.playTone(784, 0.2), 300); break;
            case 'failure': this.playTone(300, 0.2, 'sawtooth'); setTimeout(() => this.playTone(200, 0.3, 'sawtooth'), 200); break;
            case 'damage': this.playTone(150, 0.2, 'sawtooth'); break;
            case 'san_loss': this.playTone(100, 0.5, 'sine'); break;
            case 'notify': this.playTone(880, 0.1); setTimeout(() => this.playTone(1100, 0.1), 100); break;
        }
    }
};

// Initialize audio on first user interaction
document.addEventListener('click', () => SoundManager.ensureInit(), { once: true });
document.addEventListener('keydown', () => SoundManager.ensureInit(), { once: true });

// DOM Elements
const chatMessages = document.getElementById('chat-messages');
const chatInput = document.getElementById('chat-input');
const btnSend = document.getElementById('btn-send');
const suggestedActions = document.getElementById('suggested-actions');
const charInfo = document.getElementById('char-info'); // legacy, kept for compatibility

// Configure marked
if (typeof marked !== 'undefined') {
    marked.setOptions({
        breaks: true,
        gfm: true,
    });
}

function renderMarkdown(text) {
    if (typeof marked !== 'undefined') {
        try {
            const raw = marked.parse(text || '');
            if (typeof DOMPurify !== 'undefined') {
                return DOMPurify.sanitize(raw, { USE_PROFILES: { html: true } });
            }
            return raw;
        } catch (e) {
            return escapeHtml(text);
        }
    }
    return escapeHtml(text);
}

function clearSuggestedActions() {
    if (!suggestedActions) return;
    suggestedActions.innerHTML = '';
    suggestedActions.style.display = 'none';
}

function renderSuggestedActions(actions) {
    if (!suggestedActions) return;
    suggestedActions.innerHTML = '';
    const allowedTones = new Set(['investigate', 'social', 'cautious', 'danger', 'occult', 'combat']);
    const validActions = (Array.isArray(actions) ? actions : [])
        .filter(item => item && item.label && item.action)
        .slice(0, 4);

    if (!validActions.length) {
        clearSuggestedActions();
        return;
    }

    validActions.forEach(item => {
        const tone = allowedTones.has(item.tone) ? item.tone : 'investigate';
        const button = document.createElement('button');
        button.type = 'button';
        button.className = `suggestion-chip tone-${tone}`;
        if (item.notice) button.title = item.notice;

        const label = document.createElement('span');
        label.className = 'suggestion-label';
        label.textContent = item.label;
        button.appendChild(label);

        if (item.notice) {
            const notice = document.createElement('span');
            notice.className = 'suggestion-notice';
            notice.textContent = item.notice;
            button.appendChild(notice);
        }

        button.addEventListener('click', () => {
            if (isStreaming) return;
            chatInput.value = item.action;
            sendMessage();
        });

        suggestedActions.appendChild(button);
    });
    suggestedActions.style.display = 'flex';
}

// Modal helpers
function openModal(id) {
    const modal = document.getElementById(id);
    if (modal) modal.classList.add('active');
}

function closeModal(id) {
    const modal = document.getElementById(id);
    if (!modal) return;
    const content = modal.querySelector('.modal-content');
    if (content) {
        content.style.transform = 'scale(0.95)';
        content.style.opacity = '0';
    }
    setTimeout(() => {
        modal.classList.remove('active');
        if (content) {
            content.style.transform = '';
            content.style.opacity = '';
        }
    }, 200);
}

// Close modal on X click
document.querySelectorAll('.modal-close').forEach(btn => {
    btn.addEventListener('click', () => closeModal(btn.dataset.modal || btn.closest('.modal')?.id));
});

// Close modal on backdrop click
document.querySelectorAll('.modal').forEach(modal => {
    modal.addEventListener('click', (e) => {
        if (e.target === modal) closeModal(modal.id);
    });
});

// ========== Chat ==========

function addMessage(content, type = 'kp') {
    // Remove welcome message
    const welcome = chatMessages.querySelector('.welcome-message');
    if (welcome) welcome.remove();

    const div = document.createElement('div');
    div.className = `message ${type}`;
    if (type === 'player') {
        div.textContent = content;
    } else {
        div.innerHTML = renderMarkdown(content);
    }
    chatMessages.appendChild(div);
    // Only auto-scroll if user hasn't scrolled up to read history
    if (!userScrolledUp) {
        chatMessages.scrollTop = chatMessages.scrollHeight;
    }
    updateScrollButtons();
    return div;
}

function addDiceResult(detail) {
    const div = document.createElement('div');
    div.className = 'message dice-result dice-entering';
    div.innerHTML = `<span class="dice-icon">🎲</span> <span class="dice-text">${escapeHtml(detail)}</span>`;
    chatMessages.appendChild(div);

    // Trigger animation
    requestAnimationFrame(() => {
        div.classList.remove('dice-entering');
        div.classList.add('dice-revealed');
    });

    if (!userScrolledUp) {
        chatMessages.scrollTop = chatMessages.scrollHeight;
    }
    updateScrollButtons();
}

const NOTIFY_ICONS = {
    clue: '🔍',
    objective: '📋',
    insanity: '😱',
    combat: '⚔️',
    damage: '💥',
    san_loss: '🧠',
    mp_cost: '✨',
    inventory: '🎒',
    stat_change: '📈',
};

function addToolNotify(html, type = '') {
    const welcome = chatMessages.querySelector('.welcome-message');
    if (welcome) welcome.remove();
    const icon = NOTIFY_ICONS[type] || '📌';
    const div = document.createElement('div');
    div.className = `message tool-notify ${type} notify-entering`;
    div.innerHTML = `<span class="notify-icon">${escapeHtml(icon)}</span> ${html}`;
    chatMessages.appendChild(div);

    // Trigger entrance animation
    requestAnimationFrame(() => {
        div.classList.remove('notify-entering');
        div.classList.add('notify-visible');
    });

    if (!userScrolledUp) {
        chatMessages.scrollTop = chatMessages.scrollHeight;
    }
    updateScrollButtons();
}

function showLoadingIndicator() {
    const div = document.createElement('div');
    div.id = 'loading-indicator';
    div.className = 'message kp loading';
    div.innerHTML = `
        <div class="loading-dots">
            <span></span><span></span><span></span>
        </div>
        <span class="loading-text">KP正在思考...</span>
    `;
    chatMessages.appendChild(div);
    if (!userScrolledUp) {
        chatMessages.scrollTop = chatMessages.scrollHeight;
    }
    return div;
}

function removeLoadingIndicator() {
    const el = document.getElementById('loading-indicator');
    if (el) el.remove();
}

function restoreChatFromMessages(messages) {
    if (!Array.isArray(messages) || messages.length <= 2) return false;
    chatMessages.innerHTML = '';
    let restored = 0;

    for (const msg of messages) {
        if (msg.role === 'assistant' && msg.content) {
            addMessage(msg.content, 'kp');
            restored++;
        } else if (msg.role === 'user' && msg.content) {
            addMessage(msg.content, 'player');
            restored++;
        } else if (msg.role === 'tool' && msg.content) {
            try {
                const toolData = JSON.parse(msg.content);
                if (toolData.detail) {
                    addDiceResult(toolData.detail);
                    restored++;
                }
            } catch (e) {}
        }
    }

    if (!restored) {
        chatMessages.innerHTML = '';
        return false;
    }
    chatMessages.scrollTop = chatMessages.scrollHeight;
    return true;
}

async function restoreCurrentSession() {
    try {
        const response = await apiFetch('/api/session/state');
        const state = await response.json();
        const hasSession = Array.isArray(state.messages) && state.messages.length > 2;

        if (state.character) {
            currentCharacter = state.character;
            updateCharacterPanel();
        }
        if (hasSession) {
            restoreChatFromMessages(state.messages);
            renderQuestPanel(state.objectives || []);
            if (Array.isArray(state.discovered_clues)) {
                const container = document.getElementById('clues-info');
                if (container) {
                    container.innerHTML = state.discovered_clues.length
                        ? state.discovered_clues.map((clue, i) =>
                            `<div class="clue-item"><span class="clue-index">${i + 1}</span>${escapeHtml(clue)}</div>`
                          ).join('')
                        : '<p class="no-char">暂无线索</p>';
                }
            } else {
                updateCluesPanel();
            }
            clearSuggestedActions();
        }
    } catch (e) {
        console.warn('Session restore skipped:', e);
    }
}

async function sendMessage() {
    const text = chatInput.value.trim();
    if (!text || isStreaming) return;

    // Command interception
    if (text.startsWith('/')) {
        chatInput.value = '';
        clearSuggestedActions();
        return handleCommand(text);
    }

    addMessage(text, 'player');
    chatInput.value = '';
    clearSuggestedActions();
    isStreaming = true;
    btnSend.disabled = true;

    // Show loading indicator
    const loadingEl = showLoadingIndicator();

    const kpDiv = addMessage('', 'kp');
    const cursor = document.createElement('span');
    cursor.className = 'typing-cursor';

    try {
        const response = await apiFetch('/api/session/message', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ message: text }),
        });
        if (!response.body) throw new Error('浏览器不支持流式响应，或服务端未返回响应体');

        const reader = response.body.getReader();
        const decoder = new TextDecoder();
        let fullText = '';
        let renderCount = 0;
        let lineBuffer = '';

        while (true) {
            const { done, value } = await reader.read();
            if (done) break;

            const chunk = decoder.decode(value, { stream: true });
            lineBuffer += chunk;
            const lines = lineBuffer.split('\n');
            lineBuffer = lines.pop(); // 保留最后一个可能不完整的行

            for (const line of lines) {
                if (!line.startsWith('data: ')) continue;
                try {
                    const data = JSON.parse(line.slice(6));

                    if (data.content) {
                        // Remove loading indicator on first content
                        if (fullText === '') removeLoadingIndicator();
                        fullText += data.content;
                        renderCount++;
                        if (renderCount % 5 === 0) {
                            kpDiv.innerHTML = renderMarkdown(fullText);
                        }
                        kpDiv.appendChild(cursor);
                        if (!userScrolledUp) {
                            chatMessages.scrollTop = chatMessages.scrollHeight;
                        }
                    }

                    if (data.tool === 'dice_result') {
                        SoundManager.play('dice');
                        addDiceResult(data.detail);
                        if (currentCharacter) updateCharacterPanel();
                    }

                    if (data.tool === 'san_loss') {
                        SoundManager.play('san_loss');
                        addDiceResult(data.detail || `理智损失: ${data.amount}`);
                        if (data.new_san !== undefined && currentCharacter) {
                            currentCharacter.san = data.new_san;
                            updateCharacterPanel();
                        }
                        if (data.insanity === 'temporary' && data.insanity_detail) {
                            addToolNotify(`<span class="notify-label" style="color:var(--danger)">临时疯狂</span>${escapeHtml(data.insanity_detail)}`, 'insanity');
                        } else if (data.insanity === 'indefinite' && data.insanity_detail) {
                            addToolNotify(`<span class="notify-label" style="color:var(--danger)">永久疯狂</span>${escapeHtml(data.insanity_detail)}`, 'insanity');
                        }
                    }

                    if (data.tool === 'damage') {
                        SoundManager.play('damage');
                        addDiceResult(data.detail || `HP变化: ${data.actual_change}`);
                        if (data.new_hp !== undefined && currentCharacter) {
                            currentCharacter.hp = data.new_hp;
                            updateCharacterPanel();
                        }
                    }

                    if (data.tool === 'mp_cost') {
                        addDiceResult(data.detail || `MP变化: ${data.actual_change}`);
                        if (data.new_mp !== undefined && currentCharacter) {
                            currentCharacter.mp = data.new_mp;
                            updateCharacterPanel();
                        }
                    }

                    if (data.tool === 'inventory') {
                        addMessage(data.detail || `${data.action === 'add' ? '获得' : '失去'}: ${data.item}`, 'system');
                        if (currentCharacter && Array.isArray(data.inventory)) {
                            currentCharacter.inventory = data.inventory;
                        }
                        updateCharacterPanel();
                    }

                    if (data.tool === 'stat_change') {
                        addDiceResult(data.detail);
                        if (currentCharacter) updateCharacterPanel();
                    }

                    if (data.tool === 'clue_update') {
                        SoundManager.play('notify');
                        const clueActionLabels = {add:'新线索', update:'线索更新', delete:'线索删除'};
                        const clueLabel = clueActionLabels[data.action] || '线索';
                        const clueText = data.action === 'delete' ? `#${(data.index||0)+1}` : data.clue;
                        addToolNotify(`<span class="notify-label">${escapeHtml(clueLabel)}</span>${escapeHtml(clueText)}`, 'clue');
                        updateCluesPanel();
                    }

                    if (data.tool === 'objective_update') {
                        SoundManager.play('notify');
                        const actionLabel = {add:'新目标', remove:'移除', set:'更新', complete:'已完成', update:'目标更新'}[data.action] || data.action;
                        const objTexts = data.objectives.map(o => typeof o === 'string' ? o : o.text);
                        addToolNotify(`<span class="notify-label">${escapeHtml(actionLabel)}</span>${escapeHtml(objTexts.join('、'))}`, 'objective');
                        if (Array.isArray(data.current_objectives)) {
                            renderQuestPanel(data.current_objectives);
                        } else {
                            updateQuestPanel();
                        }
                    }

                    if (data.tool === 'combat') {
                        SoundManager.play('dice');
                        const defenseLabel = {dodge:'闪避', fight_back:'反击', none:'无防御'}[data.defense_type] || data.defense_type;
                        let combatHtml = `<div class="combat-header-line"><strong>${escapeHtml(data.attacker)}</strong> → <strong>${escapeHtml(data.defender)}</strong></div>`;
                        combatHtml += `<div class="combat-roll-line">攻击(${escapeHtml(data.weapon_skill)}): ${escapeHtml(data.attacker_roll)} → ${escapeHtml(data.attacker_result)}</div>`;
                        if (data.defense_type !== 'none') {
                            combatHtml += `<div class="combat-roll-line">防御(${escapeHtml(defenseLabel)}): ${escapeHtml(data.defender_roll)} → ${escapeHtml(data.defender_result)}</div>`;
                        }
                        if (data.hit) {
                            SoundManager.play('damage');
                            combatHtml += `<div class="combat-hit">命中！伤害: ${escapeHtml(data.damage_detail)}</div>`;
                        } else {
                            SoundManager.play('success');
                            combatHtml += `<div class="combat-miss">未命中</div>`;
                        }
                        addToolNotify(combatHtml, 'combat');
                        if (data.hit && currentCharacter) updateCharacterPanel();
                    }

                    if (data.tool === 'combat_state') {
                        SoundManager.play('notify');
                        addToolNotify(`<span class="notify-label">战斗状态</span>${escapeHtml(data.detail || '战斗状态已更新')}`, 'combat');
                        if (data.combat && currentCharacter) {
                            const player = (data.combat.combatants || []).find(c => c.is_player || c.name === currentCharacter.name);
                            if (player) {
                                currentCharacter.hp = player.hp;
                                currentCharacter.max_hp = player.max_hp;
                                updateCharacterPanel();
                            }
                        }
                    }

                    if (data.tool === 'suggest_actions') {
                        renderSuggestedActions(data.actions || []);
                    }

                    if (data.error) {
                        addMessage(`[错误] ${data.error}`, 'system');
                    }

                    if (data.done) {
                        kpDiv.innerHTML = renderMarkdown(fullText);
                        cursor.remove();
                        updateQuestPanel();
                        updateCluesPanel();
                        updateCharacterPanel();
                    }
                } catch (e) { console.error('SSE parse error:', e); }
            }
        }
    } catch (error) {
        removeLoadingIndicator();
        kpDiv.innerHTML = `<span style="color:var(--danger)">连接错误: ${escapeHtml(error.message)}</span>`;
        cursor.remove();
    }

    isStreaming = false;
    btnSend.disabled = false;
}

// ========== Console Commands ==========

const COMMANDS = {
    help:   { usage: '/help [命令名]',       desc: '显示帮助信息' },
    dice:   { usage: '/dice <表达式>',       desc: '自由骰点，如 /dice 2d6+3' },
    roll:   { usage: '/roll <技能> [奖励骰] [惩罚骰]', desc: '技能检定' },
    attr:   { usage: '/attr <属性缩写>',     desc: '属性检定，如 /attr dex' },
    luck:   { usage: '/luck',               desc: '幸运检定' },
    san:    { usage: '/san <数值>',          desc: '扣除理智值，如 /san 5' },
    hp:     { usage: '/hp <数值>',           desc: '修改HP，如 /hp -3 或 /hp +2' },
    attack: { usage: '/attack <技能> <伤害>', desc: '攻击检定+伤害，如 /attack 手枪 1d10' },
    inv:    { usage: '/inv',                desc: '查看背包物品' },
    get:    { usage: '/get <物品名> [数量]', desc: '获得物品' },
    drop:   { usage: '/drop <物品名> [数量]', desc: '丢弃物品' },
    char:   { usage: '/char',               desc: '查看角色卡详情' },
    skill:  { usage: '/skill <技能名>',      desc: '查看技能详情' },
    db:     { usage: '/db',                 desc: '查看伤害加值/体格/移动' },
    clue:   { usage: '/clue <内容>',         desc: '记录一条线索' },
    clues:  { usage: '/clues',              desc: '查看已发现的线索' },
    editclue:{ usage: '/editclue <编号> <内容>', desc: '修改指定线索' },
    npc:    { usage: '/npc',                desc: '查看NPC状态' },
    scenario:{ usage: '/scenario',          desc: '查看当前模组信息' },
    save:   { usage: '/save [存档名]',       desc: '快速存档' },
    clear:  { usage: '/clear',              desc: '清空聊天记录' },
    // 调试命令
    sethp:  { usage: '/sethp <数值>',        desc: '[GM] 直接设置HP' },
    setmp:  { usage: '/setmp <数值>',        desc: '[GM] 直接设置MP' },
    setsan: { usage: '/setsan <数值>',       desc: '[GM] 直接设置SAN' },
    setluck:{ usage: '/setluck <数值>',      desc: '[GM] 直接设置LUCK' },
    setattr:{ usage: '/setattr <属性> <值>', desc: '[GM] 设置属性，如 /setattr str 80' },
    setskill:{ usage: '/setskill <技能> <值>', desc: '[GM] 设置技能值' },
    heal:   { usage: '/heal',               desc: '[GM] HP/MP/SAN全回复' },
    insanity:{ usage: '/insanity',          desc: '[GM] 触发临时疯狂' },
    rmclue: { usage: '/rmclue <编号>',       desc: '[GM] 删除线索' },
    complete:{ usage: '/complete <编号>',    desc: '[GM] 标记委托完成' },
    debug:  { usage: '/debug',              desc: '[GM] 查看调试信息' },
    inject: { usage: '/inject <消息>',       desc: '[GM] 注入系统消息' },
    log:    { usage: '/log [行数]',          desc: '[GM] 查看运行日志' },
};

async function handleCommand(text) {
    const parts = text.trim().split(/\s+/);
    const cmd = parts[0].slice(1).toLowerCase(); // remove leading /
    const args = parts.slice(1);

    addMessage(text, 'player');

    // Client-side only commands
    if (cmd === 'help') {
        return cmdHelp(args);
    }
    if (cmd === 'clear') {
        chatMessages.innerHTML = '';
        addMessage('聊天记录已清空', 'system');
        return;
    }
    if (cmd === 'save') {
        return cmdSave(args);
    }

    // Commands that need backend /api/command
    try {
        const response = await fetch(API_BASE + '/api/command', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ command: cmd, args }),
        });
        const data = await response.json();

        if (!data.ok) {
            addMessage(data.error || '命令执行失败', 'system');
            return;
        }

        switch (data.type) {
            case 'check':
                addDiceResult(data.detail);
                break;
            case 'san':
            case 'status':
                addMessage(data.detail, 'kp');
                if (data.hp !== undefined && currentCharacter) currentCharacter.hp = data.hp;
                if (data.max_hp !== undefined && currentCharacter) currentCharacter.max_hp = data.max_hp;
                if (data.san !== undefined && currentCharacter) currentCharacter.san = data.san;
                if (data.max_san !== undefined && currentCharacter) currentCharacter.max_san = data.max_san;
                updateCharacterPanel();
                break;
            case 'attack':
                addMessage(data.detail, 'kp');
                updateCharacterPanel();
                break;
            case 'char':
            case 'skill':
            case 'info':
                addMessage(data.detail, 'system');
                break;
            default:
                addMessage(data.detail || '命令执行成功', 'system');
        }

        // Refresh character panel after state-changing commands
        if (['san', 'hp', 'attack', 'sethp', 'setmp', 'setsan', 'setluck', 'setattr', 'setskill', 'heal'].includes(cmd)) {
            updateCharacterPanel();
        }
    } catch (error) {
        addMessage(`命令执行错误: ${error.message}`, 'system');
    }
}

function cmdHelp(args) {
    if (args.length > 0) {
        const cmdName = args[0].toLowerCase();
        const c = COMMANDS[cmdName];
        if (c) {
            addMessage(`${c.usage}\n${c.desc}`, 'system');
        } else {
            addMessage(`未知命令: /${cmdName}`, 'system');
        }
        return;
    }

    let helpText = '=== 控制台命令 ===\n\n';
    for (const [name, c] of Object.entries(COMMANDS)) {
        helpText += `  ${c.usage.padEnd(30)} ${c.desc}\n`;
    }
    helpText += '\n输入 /help <命令名> 查看详细用法';
    addMessage(helpText, 'system');
}

function cmdCharView() {
    if (!currentCharacter) {
        addMessage('未加载角色，请先开始游戏', 'system');
        return;
    }
    const c = currentCharacter;
    const skills = Object.values(c.skills)
        .filter(s => s.total > 0)
        .sort((a, b) => b.total - a.total)
        .map(s => `  ${s.name}: ${s.total}`)
        .join('\n');

    const text = [
        `=== ${c.name} ===`,
        `${c.occupation} · ${c.age}岁 · ${c.gender || '未设定'}`,
        c.birthplace ? `出身: ${c.birthplace}` : '',
        c.residence ? `居住地: ${c.residence}` : '',
        '',
        '--- 属性 ---',
        `STR:${c.str_} CON:${c.con} SIZ:${c.siz} DEX:${c.dex}`,
        `APP:${c.app} INT:${c.int_} POW:${c.pow} EDU:${c.edu}`,
        `DB:${calcDB(c.str_+c.siz)} 体格:${calcBuild(c.str_+c.siz)} 移动力:${calcMove(c.dex,c.str_,c.siz,c.age)} 闪避:${Math.floor(c.dex/2)}`,
        '',
        '--- 状态 ---',
        `HP: ${c.hp}/${c.max_hp}  MP: ${c.mp}/${c.max_mp}`,
        `SAN: ${c.san}/${c.max_san}  LUCK: ${c.luck}`,
    ];
    // 背景信息
    const bgFields = [
        ['外貌', c.appearance], ['信念', c.beliefs], ['重要之人', c.significant_people],
        ['意义非凡之地', c.meaningful_locations], ['珍贵之物', c.treasured_possessions],
        ['特质', c.traits], ['恐惧/狂躁', c.phobias_manias], ['伤疤', c.injuries_scars],
        ['神秘学典籍', c.arcane_tomes], ['奇异接触', c.encounters_strange],
        ['同行调查员', c.fellow_investigators],
    ].filter(([,v]) => v);
    if (bgFields.length > 0) {
        text.push('', '--- 调查员背景 ---');
        bgFields.forEach(([label, val]) => text.push(`${label}: ${val}`));
    }
    if (c.cash_on_hand || c.assets) {
        text.push('', '--- 经济 ---');
        if (c.cash_on_hand) text.push(`现金: ${c.cash_on_hand}`);
        if (c.assets) text.push(`资产: ${c.assets}`);
    }
    text.push('', '--- 技能 ---', skills || '  (无)');
    addMessage(text.join('\n').replace(/\n\n\n+/g, '\n\n'), 'system');
}

async function cmdSave(args) {
    const name = args.join(' ') || '快速存档';
    try {
        const response = await fetch(API_BASE + '/api/session/save', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                name,
                character_id: currentCharacter?.id || null,
            }),
        });
        const data = await response.json();
        addMessage(`存档成功: ${name} (ID: ${data.id})`, 'system');
    } catch (error) {
        addMessage(`存档失败: ${error.message}`, 'system');
    }
}

// Send button and Enter key
btnSend.addEventListener('click', sendMessage);
chatInput.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' && !e.shiftKey) {
        e.preventDefault();
        sendMessage();
    }
});

// Scroll buttons & message counter
function updateScrollButtons() {
    const container = document.getElementById('scroll-buttons');
    const messages = chatMessages.querySelectorAll('.message');
    if (messages.length === 0) {
        container.style.display = 'none';
        return;
    }
    container.style.display = 'flex';
    document.getElementById('msg-counter').textContent = `${messages.length} 条消息`;
}

document.getElementById('btn-scroll-top').addEventListener('click', () => {
    chatMessages.scrollTop = 0;
    userScrolledUp = true;
});

document.getElementById('btn-scroll-bottom').addEventListener('click', () => {
    chatMessages.scrollTop = chatMessages.scrollHeight;
    userScrolledUp = false;
});

chatMessages.addEventListener('scroll', () => {
    const distFromBottom = chatMessages.scrollHeight - chatMessages.scrollTop - chatMessages.clientHeight;
    const nearBottom = distFromBottom < 100;
    userScrolledUp = !nearBottom;
    document.getElementById('btn-scroll-bottom').style.opacity = nearBottom ? '0.4' : '1';
});

// ========== New Game ==========

document.getElementById('btn-new-session').addEventListener('click', async () => {
    await loadScenarios();
    await loadCharacterSelect();
    openModal('modal-new-game');
});

async function loadScenarios() {
    try {
        const response = await apiFetch('/api/scenarios');
        const scenarios = await response.json();
        const select = document.getElementById('select-scenario');
        select.innerHTML = '<option value="">自由模式（无预设模组）</option>';
        scenarios.forEach(s => {
            select.innerHTML += `<option value="${escapeHtml(s.id)}">${escapeHtml(s.name)} (${escapeHtml(s.era)})</option>`;
        });
    } catch (e) {}
}

async function loadCharacterSelect() {
    try {
        const response = await apiFetch('/api/characters');
        const characters = await response.json();
        const select = document.getElementById('select-character');
        select.innerHTML = '<option value="">无角色（先创建角色）</option>';
        characters.forEach(c => {
            select.innerHTML += `<option value="${escapeHtml(c.id)}">${escapeHtml(c.name)}</option>`;
        });
    } catch (e) {}
}

document.getElementById('btn-start-game').addEventListener('click', async () => {
    const scenarioId = document.getElementById('select-scenario').value;
    const charId = document.getElementById('select-character').value;
    const btn = document.getElementById('btn-start-game');
    const status = document.getElementById('start-game-status');
    const originalText = btn.textContent;

    try {
        btn.disabled = true;
        btn.textContent = '启动中...';
        if (status) {
            status.textContent = scenarioId
                ? '正在加载模组、检索背景并生成开场，请稍候...'
                : '正在生成自由模式开场，请稍候...';
            status.style.display = 'block';
        }
        const response = await apiFetch('/api/session/start', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                scenario_id: scenarioId || null,
                character_id: charId ? parseInt(charId) : null,
            }),
        });
        const data = await response.json();

        if (data.character) {
            currentCharacter = data.character;
            updateCharacterPanel();
        }

        // Clear chat and show KP's opening
        chatMessages.innerHTML = '';
        clearSuggestedActions();
        addMessage(data.reply, 'kp');
        updateQuestPanel();
        updateCluesPanel();
        closeModal('modal-new-game');
    } catch (error) {
        showToast('启动游戏失败: ' + error.message, 'error');
    } finally {
        btn.disabled = false;
        btn.textContent = originalText;
        if (status) {
            status.style.display = 'none';
            status.textContent = '';
        }
    }
});

document.getElementById('btn-create-char-inline').addEventListener('click', () => {
    openModal('modal-create-char');
    initSkillsEditor(null);
    document.getElementById('skills-editor').style.display = 'block';
    document.getElementById('btn-toggle-skills').textContent = '收起编辑';
    document.getElementById('skills-import').value = '';
});

// ========== Character Creation ==========

document.getElementById('btn-roll-attrs').addEventListener('click', async () => {
    try {
        const response = await fetch(API_BASE + '/api/characters/roll', { method: 'POST' });
        const data = await response.json();
        document.getElementById('attr-str').value = data.str_;
        document.getElementById('attr-con').value = data.con;
        document.getElementById('attr-siz').value = data.siz;
        document.getElementById('attr-dex').value = data.dex;
        document.getElementById('attr-app').value = data.app;
        document.getElementById('attr-int').value = data.int_;
        document.getElementById('attr-pow').value = data.pow;
        document.getElementById('attr-edu').value = data.edu;
        document.getElementById('attr-luck').value = data.luck || 50;
    } catch (e) {}
});

// --- AI Character Generation ---
document.getElementById('btn-ai-generate').addEventListener('click', async () => {
    const desc = document.getElementById('ai-char-description').value.trim();
    if (!desc) return;

    const btn = document.getElementById('btn-ai-generate');
    const status = document.getElementById('ai-generate-status');
    btn.disabled = true;
    btn.textContent = '生成中...';
    status.textContent = 'AI正在构思角色，请稍候...';
    status.style.color = 'var(--text-dim)';

    try {
        const response = await fetch(API_BASE + '/api/characters/generate', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ description: desc }),
        });
        const data = await response.json();
        if (data.error) throw new Error(data.error);

        const c = data.character;
        // Fill basic info
        document.getElementById('char-name').value = c.name || '';
        document.getElementById('char-age').value = c.age || 25;
        document.getElementById('char-gender').value = c.gender || '';
        document.getElementById('char-occupation').value = c.occupation || '';
        document.getElementById('char-birthplace').value = c.birthplace || '';
        document.getElementById('char-residence').value = c.residence || '';
        document.getElementById('char-appearance').value = c.appearance || '';
        document.getElementById('char-backstory').value = c.backstory || '';
        document.getElementById('char-beliefs').value = c.beliefs || '';
        document.getElementById('char-significant-people').value = c.significant_people || '';
        document.getElementById('char-meaningful-locations').value = c.meaningful_locations || '';
        document.getElementById('char-treasured-possessions').value = c.treasured_possessions || '';
        document.getElementById('char-traits').value = c.traits || '';
        document.getElementById('char-phobias-manias').value = c.phobias_manias || '';
        document.getElementById('char-injuries-scars').value = c.injuries_scars || '';
        document.getElementById('char-arcane-tomes').value = c.arcane_tomes || '';
        document.getElementById('char-encounters-strange').value = c.encounters_strange || '';
        document.getElementById('char-fellow-investigators').value = c.fellow_investigators || '';
        document.getElementById('char-cash').value = c.cash_on_hand || '';
        document.getElementById('char-assets').value = c.assets || '';

        // Fill attributes
        document.getElementById('attr-str').value = c.str_;
        document.getElementById('attr-con').value = c.con;
        document.getElementById('attr-siz').value = c.siz;
        document.getElementById('attr-dex').value = c.dex;
        document.getElementById('attr-app').value = c.app;
        document.getElementById('attr-int').value = c.int_;
        document.getElementById('attr-pow').value = c.pow;
        document.getElementById('attr-edu').value = c.edu;
        document.getElementById('attr-luck').value = c.luck || 50;

        // Fill skills
        initSkillsEditor(c.skills);
        document.getElementById('skills-editor').style.display = 'block';
        document.getElementById('btn-toggle-skills').textContent = '收起编辑';

        // Store generated character data (including inventory) for save
        currentCharacter = c;

        const skillCount = Object.keys(c.skills || {}).length;
        const itemCount = (c.inventory || []).length;
        status.textContent = `生成完成！${skillCount}个技能，${itemCount}件物品`;
        status.style.color = 'var(--success)';
    } catch (error) {
        status.textContent = error.message || '生成失败，请重试';
        status.style.color = 'var(--danger)';
    } finally {
        btn.disabled = false;
        btn.textContent = 'AI 生成';
    }
});

// --- Skills Editor ---

const DEFAULT_SKILLS = {
    "会计": 5, "人类学": 1, "估价": 5, "考古学": 1, "取悦": 15, "攀爬": 20,
    "计算机使用": 5, "信用评级": 0, "乔装": 5, "汽车驾驶": 20, "电气维修": 10,
    "电子学": 1, "话术": 5, "急救": 30, "历史": 5, "恐吓": 15, "跳跃": 20,
    "法律": 5, "图书馆使用": 20, "聆听": 20, "锁匠": 1, "机械维修": 10,
    "医学": 1, "博物学": 10, "领航": 10, "神秘学": 5, "操作重型机械": 1,
    "说服": 10, "精神分析": 1, "心理学": 10, "骑术": 5, "妙手": 10,
    "侦查": 25, "潜行": 20, "生存": 10, "游泳": 20, "投掷": 20,
    "追踪": 10, "潜水": 1, "爆破": 1, "读唇": 1, "催眠": 1,
    "炮术": 1, "斗殴": 25, "手枪": 20, "步枪/霰弹枪": 25, "冲锋枪": 15,
    "弓术": 15, "链锯": 10, "鞭": 5, "剑": 20, "矛": 20,
    "摄影": 5, "生物学": 1, "母语": 0, "克苏鲁神话": 0, "动物驯养": 5,
};

let skillsEditorData = {};

function initSkillsEditor(skills) {
    skillsEditorData = {};
    // Merge defaults with provided skills
    for (const [name, base] of Object.entries(DEFAULT_SKILLS)) {
        skillsEditorData[name] = base;
    }
    if (skills) {
        for (const [name, data] of Object.entries(skills)) {
            const total = typeof data === 'object' ? (data.base + (data.occupation||0) + (data.interest||0)) : data;
            if (total > 0) skillsEditorData[name] = total;
        }
    }
    renderSkillsGrid();
}

function renderSkillsGrid() {
    const grid = document.getElementById('skills-grid');
    if (!grid) return;
    const sorted = Object.entries(skillsEditorData).sort((a, b) => a[0].localeCompare(b[0], 'zh'));
    grid.innerHTML = sorted.map(([name, val]) => `
        <div class="skill-item">
            <label title="${escapeHtml(name)}">${escapeHtml(name)}</label>
            <input type="number" class="skill-input" data-skill="${escapeHtml(name)}" value="${escapeHtml(val)}" min="0" max="99">
        </div>
    `).join('');
}

function readSkillsFromEditor() {
    const skills = {};
    document.querySelectorAll('.skill-input').forEach(input => {
        const name = input.dataset.skill;
        const val = parseInt(input.value) || 0;
        const base = DEFAULT_SKILLS[name] || 0;
        const extra = Math.max(0, val - base);
        skills[name] = { name, base, occupation: extra, interest: 0 };
    });
    return skills;
}

document.getElementById('btn-toggle-skills').addEventListener('click', () => {
    const editor = document.getElementById('skills-editor');
    const btn = document.getElementById('btn-toggle-skills');
    if (editor.style.display === 'none') {
        editor.style.display = 'block';
        btn.textContent = '收起编辑';
        if (!document.querySelector('.skill-input')) renderSkillsGrid();
    } else {
        editor.style.display = 'none';
        btn.textContent = '展开编辑';
    }
});

// --- .st Format Parser ---

function parseSTFormat(text) {
    const result = { attrs: {}, skills: {} };

    // Extract character name: after ".st" and before first "-"
    const nameMatch = text.match(/\.st\s+(.+?)[-—]/);
    if (nameMatch) {
        result.name = nameMatch[1].trim();
    }

    // Attribute aliases -> internal keys
    const attrAliases = {
        '力量': 'str', 'str': 'str',
        '敏捷': 'dex', 'dex': 'dex',
        '意志': 'pow', 'pow': 'pow',
        '体质': 'con', 'con': 'con',
        '外貌': 'app', 'app': 'app',
        '教育': 'edu', 'edu': 'edu',
        '体型': 'siz', 'siz': 'siz',
        '智力': 'int', 'int': 'int',
        '灵感': 'int',  // 灵感 = INT
    };

    // Skill aliases -> canonical names
    const skillAliases = {
        '会计': '会计', '人类学': '人类学', '估价': '估价', '考古学': '考古学',
        '取悦': '取悦', '魅惑': '取悦', '攀爬': '攀爬',
        '计算机': '计算机使用', '计算机使用': '计算机使用', '电脑': '计算机使用',
        '信用': '信用评级', '信誉': '信用评级', '信用评级': '信用评级',
        '克苏鲁': '克苏鲁神话', '克苏鲁神话': '克苏鲁神话', 'cm': '克苏鲁神话',
        '乔装': '乔装', '闪避': '闪避',
        '汽车': '汽车驾驶', '驾驶': '汽车驾驶', '汽车驾驶': '汽车驾驶',
        '电气维修': '电气维修', '电子学': '电子学',
        '话术': '话术', '斗殴': '斗殴', '手枪': '手枪',
        '急救': '急救', '历史': '历史', '恐吓': '恐吓', '跳跃': '跳跃',
        '母语': '母语', '法律': '法律',
        '图书馆': '图书馆使用', '图书馆使用': '图书馆使用',
        '聆听': '聆听', '开锁': '锁匠', '撬锁': '锁匠', '锁匠': '锁匠',
        '机械维修': '机械维修', '医学': '医学',
        '博物学': '博物学', '自然学': '博物学',
        '领航': '领航', '导航': '领航',
        '神秘学': '神秘学',
        '重型操作': '操作重型机械', '重型机械': '操作重型机械', '操作重型机械': '操作重型机械', '重型': '操作重型机械',
        '说服': '说服', '精神分析': '精神分析', '心理学': '心理学',
        '骑术': '骑术', '妙手': '妙手', '侦查': '侦查', '潜行': '潜行',
        '生存': '生存', '游泳': '游泳', '投掷': '投掷', '追踪': '追踪',
        '动物驯养': '动物驯养', '潜水': '潜水', '爆破': '爆破',
        '读唇': '读唇', '催眠': '催眠', '炮术': '炮术',
        '步枪': '步枪/霰弹枪', '霰弹枪': '步枪/霰弹枪', '冲锋枪': '冲锋枪',
        '弓术': '弓术', '链锯': '链锯', '鞭': '鞭', '剑': '剑', '矛': '矛',
        'san值': 'san值', 'san': 'san值', '理智': 'san值', '理智值': 'san值',
        '运气': '运气', '幸运': '运气', 'luck': '运气',
        '魔法': '魔法', 'mp': '魔法',
        '体力': '体力', 'hp': '体力',
    };

    // Parse: match Chinese name + number OR English key + number
    // Pattern: (Chinese chars or English letters)(number)
    const tokenRegex = /([一-鿿]+|[a-zA-Z]+)\s*(\d+)/g;
    let match;
    while ((match = tokenRegex.exec(text)) !== null) {
        const key = match[1].toLowerCase();
        const val = parseInt(match[2]);

        // Check attributes first
        if (attrAliases[key]) {
            result.attrs[attrAliases[key]] = val;
            continue;
        }

        // Check skills
        if (skillAliases[match[1]]) {
            const canonical = skillAliases[match[1]];
            result.skills[canonical] = val;
            continue;
        }

        // Check lowercase key for aliases
        if (skillAliases[key]) {
            result.skills[skillAliases[key]] = val;
        }
    }

    return result;
}

document.getElementById('btn-import-st').addEventListener('click', () => {
    const text = document.getElementById('skills-import').value.trim();
    if (!text) return;

    const parsed = parseSTFormat(text);

    // Fill attributes
    if (parsed.attrs.str) document.getElementById('attr-str').value = parsed.attrs.str;
    if (parsed.attrs.con) document.getElementById('attr-con').value = parsed.attrs.con;
    if (parsed.attrs.siz) document.getElementById('attr-siz').value = parsed.attrs.siz;
    if (parsed.attrs.dex) document.getElementById('attr-dex').value = parsed.attrs.dex;
    if (parsed.attrs.app) document.getElementById('attr-app').value = parsed.attrs.app;
    if (parsed.attrs.int) document.getElementById('attr-int').value = parsed.attrs.int;
    if (parsed.attrs.pow) document.getElementById('attr-pow').value = parsed.attrs.pow;
    if (parsed.attrs.edu) document.getElementById('attr-edu').value = parsed.attrs.edu;

    // Fill name
    if (parsed.name) {
        document.getElementById('char-name').value = parsed.name;
    }

    // Merge skills into editor
    for (const [name, val] of Object.entries(parsed.skills)) {
        if (name === 'san值' || name === '运气' || name === '魔法' || name === '体力') continue;
        skillsEditorData[name] = val;
    }

    // Open skills editor and render
    document.getElementById('skills-editor').style.display = 'block';
    document.getElementById('btn-toggle-skills').textContent = '收起编辑';
    renderSkillsGrid();

    // Show feedback
    const attrCount = Object.keys(parsed.attrs).length;
    const skillCount = Object.keys(parsed.skills).filter(k => !['san值','运气','魔法','体力'].includes(k)).length;
    addMessage(`导入成功: ${attrCount} 项属性, ${skillCount} 项技能`, 'system');
});

// --- Clear Character Form ---

document.getElementById('btn-clear-char').addEventListener('click', () => {
    const modal = document.getElementById('modal-create-char');
    modal.querySelectorAll('input[type="text"], input[type="number"], textarea').forEach(el => {
        el.value = el.tagName === 'INPUT' && el.type === 'number' ? '0' : '';
    });
    modal.querySelectorAll('select').forEach(el => el.selectedIndex = 0);
    // Reinitialize skills editor with defaults
    initSkillsEditor(null);
    document.getElementById('skills-editor').style.display = 'block';
    document.getElementById('btn-toggle-skills').textContent = '收起编辑';
    document.getElementById('skills-import').value = '';
});

// --- Save Character ---

document.getElementById('btn-save-char').addEventListener('click', async () => {
    const skills = readSkillsFromEditor();
    const charData = {
        name: document.getElementById('char-name').value || '未命名调查员',
        age: parseInt(document.getElementById('char-age').value) || 25,
        gender: document.getElementById('char-gender').value,
        occupation: document.getElementById('char-occupation').value,
        birthplace: document.getElementById('char-birthplace').value,
        residence: document.getElementById('char-residence').value,
        appearance: document.getElementById('char-appearance').value,
        backstory: document.getElementById('char-backstory').value,
        beliefs: document.getElementById('char-beliefs').value,
        significant_people: document.getElementById('char-significant-people').value,
        meaningful_locations: document.getElementById('char-meaningful-locations').value,
        treasured_possessions: document.getElementById('char-treasured-possessions').value,
        traits: document.getElementById('char-traits').value,
        phobias_manias: document.getElementById('char-phobias-manias').value,
        injuries_scars: document.getElementById('char-injuries-scars').value,
        arcane_tomes: document.getElementById('char-arcane-tomes').value,
        encounters_strange: document.getElementById('char-encounters-strange').value,
        fellow_investigators: document.getElementById('char-fellow-investigators').value,
        cash_on_hand: document.getElementById('char-cash').value,
        assets: document.getElementById('char-assets').value,
        str_: parseInt(document.getElementById('attr-str').value) || 50,
        con: parseInt(document.getElementById('attr-con').value) || 50,
        siz: parseInt(document.getElementById('attr-siz').value) || 50,
        dex: parseInt(document.getElementById('attr-dex').value) || 50,
        app: parseInt(document.getElementById('attr-app').value) || 50,
        int_: parseInt(document.getElementById('attr-int').value) || 50,
        pow: parseInt(document.getElementById('attr-pow').value) || 50,
        edu: parseInt(document.getElementById('attr-edu').value) || 50,
        luck: parseInt(document.getElementById('attr-luck').value) || 50,
        skills: skills,
        inventory: currentCharacter?.inventory || [],
    };

    try {
        const existingId = currentCharacter?.id;
        const url = existingId ? `/api/characters/${existingId}` : '/api/characters';
        const method = existingId ? 'PUT' : 'POST';
        const response = await apiFetch(url, {
            method,
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(charData),
        });
        const data = await response.json();
        currentCharacter = data.character;
        currentCharacter.id = data.id || existingId;
        updateCharacterPanel();
        closeModal('modal-create-char');

        // Update character select if new game modal is open
        await loadCharacterSelect();
        if (currentCharacter.id) {
            document.getElementById('select-character').value = currentCharacter.id;
        }
    } catch (error) {
        showToast('保存角色失败: ' + error.message, 'error');
    }
});

document.getElementById('btn-character').addEventListener('click', () => {
    openModal('modal-create-char');
    if (currentCharacter) {
        document.getElementById('char-name').value = currentCharacter.name || '';
        document.getElementById('char-age').value = currentCharacter.age || 25;
        document.getElementById('char-gender').value = currentCharacter.gender || '';
        document.getElementById('char-occupation').value = currentCharacter.occupation || '';
        document.getElementById('char-birthplace').value = currentCharacter.birthplace || '';
        document.getElementById('char-residence').value = currentCharacter.residence || '';
        document.getElementById('char-appearance').value = currentCharacter.appearance || '';
        document.getElementById('char-backstory').value = currentCharacter.backstory || '';
        document.getElementById('char-beliefs').value = currentCharacter.beliefs || '';
        document.getElementById('char-significant-people').value = currentCharacter.significant_people || '';
        document.getElementById('char-meaningful-locations').value = currentCharacter.meaningful_locations || '';
        document.getElementById('char-treasured-possessions').value = currentCharacter.treasured_possessions || '';
        document.getElementById('char-traits').value = currentCharacter.traits || '';
        document.getElementById('char-phobias-manias').value = currentCharacter.phobias_manias || '';
        document.getElementById('char-injuries-scars').value = currentCharacter.injuries_scars || '';
        document.getElementById('char-arcane-tomes').value = currentCharacter.arcane_tomes || '';
        document.getElementById('char-encounters-strange').value = currentCharacter.encounters_strange || '';
        document.getElementById('char-fellow-investigators').value = currentCharacter.fellow_investigators || '';
        document.getElementById('char-cash').value = currentCharacter.cash_on_hand || '';
        document.getElementById('char-assets').value = currentCharacter.assets || '';
        document.getElementById('attr-str').value = currentCharacter.str_;
        document.getElementById('attr-con').value = currentCharacter.con;
        document.getElementById('attr-siz').value = currentCharacter.siz;
        document.getElementById('attr-dex').value = currentCharacter.dex;
        document.getElementById('attr-app').value = currentCharacter.app;
        document.getElementById('attr-int').value = currentCharacter.int_;
        document.getElementById('attr-pow').value = currentCharacter.pow;
        document.getElementById('attr-edu').value = currentCharacter.edu;
        document.getElementById('attr-luck').value = currentCharacter.luck || 50;
        initSkillsEditor(currentCharacter.skills);
    } else {
        initSkillsEditor(null);
    }
    // Reset editor visibility
    document.getElementById('skills-editor').style.display = 'block';
    document.getElementById('btn-toggle-skills').textContent = '收起编辑';
    document.getElementById('skills-import').value = '';
});

// ========== Derived Stat Calculations ==========

function calcDB(total) {
    if (total <= 64) return '-2';
    if (total <= 84) return '-1';
    if (total <= 124) return '0';
    if (total <= 164) return '+1d4';
    if (total <= 204) return '+1d6';
    return '+' + (Math.floor((total - 205) / 80) + 2) + 'd6';
}

function calcBuild(total) {
    if (total <= 64) return -2;
    if (total <= 84) return -1;
    if (total <= 124) return 0;
    if (total <= 164) return 1;
    if (total <= 204) return 2;
    return Math.floor((total - 205) / 80) + 3;
}

function calcMove(dex, str, siz, age) {
    let move;
    if (dex > str && dex > siz) move = 9;
    else if (str > dex && siz > dex) move = 7;
    else move = 8;
    if (age >= 40) move--;
    return move;
}

// ========== Character Panel ==========

function updateCharacterPanel() {
    if (!currentCharacter) {
        charInfo.innerHTML = '<p class="no-char">尚未创建角色</p>';
        return;
    }

    const c = currentCharacter;
    const hpPct = safePercent((c.hp / c.max_hp) * 100);
    const mpPct = safePercent((c.mp / c.max_mp) * 100);
    const sanPct = safePercent((c.san / c.max_san) * 100);

    const attrs = [
        ['STR', c.str_], ['CON', c.con], ['SIZ', c.siz], ['DEX', c.dex],
        ['INT', c.int_], ['POW', c.pow], ['EDU', c.edu], ['LUCK', c.luck],
        ['DB', calcDB(c.str_ + c.siz)], ['闪避', Math.floor(c.dex / 2)],
    ];

    charInfo.innerHTML = `
        <div class="char-status">
            <div class="char-name">${escapeHtml(c.name)}</div>
            <div class="char-meta">${escapeHtml(c.occupation || '')} · ${escapeHtml(c.age)}岁</div>
            <div class="stat-bar">
                <span class="stat-bar-label">HP</span>
                <div class="stat-bar-track"><div class="stat-bar-fill hp" style="width:${hpPct}%"></div></div>
                <span class="stat-bar-val">${escapeHtml(c.hp)}/${escapeHtml(c.max_hp)}</span>
            </div>
            <div class="stat-bar">
                <span class="stat-bar-label">MP</span>
                <div class="stat-bar-track"><div class="stat-bar-fill mp" style="width:${mpPct}%"></div></div>
                <span class="stat-bar-val">${escapeHtml(c.mp)}/${escapeHtml(c.max_mp)}</span>
            </div>
            <div class="stat-bar">
                <span class="stat-bar-label">SAN</span>
                <div class="stat-bar-track"><div class="stat-bar-fill san" style="width:${sanPct}%"></div></div>
                <span class="stat-bar-val">${escapeHtml(c.san)}/${escapeHtml(c.max_san)}</span>
            </div>
            <div class="attr-mini">
                ${attrs.map(([l, v]) => `<span><b>${escapeHtml(l)}</b> ${escapeHtml(v)}</span>`).join('')}
            </div>
        </div>
    `;

    updateInventoryPanel();
    updateQuestPanel();
    updateCluesPanel();
}

// ========== Quest Panel ==========

function renderQuestPanel(objectives) {
    const container = document.getElementById('quest-info');
    if (!container) return;
    if (objectives && objectives.length > 0) {
        container.innerHTML = objectives.map((obj) => {
            const text = typeof obj === 'string' ? obj : obj.text;
            const completed = typeof obj === 'object' && obj.completed;
            const cls = completed ? 'quest-item completed' : 'quest-item';
            return `<div class="${cls}">${escapeHtml(text)}</div>`;
        }).join('');
    } else {
        container.innerHTML = '<p class="no-char">暂无委托</p>';
    }
}

async function updateQuestPanel() {
    const container = document.getElementById('quest-info');
    if (!container) return;
    try {
        const response = await apiFetch('/api/session/quest');
        const data = await response.json();
        renderQuestPanel(data.objectives || []);
    } catch (e) {}
}

async function updateCluesPanel() {
    const container = document.getElementById('clues-info');
    if (!container) return;
    try {
        const response = await apiFetch('/api/session/quest');
        const data = await response.json();

        if (data.clues && data.clues.length > 0) {
            container.innerHTML = data.clues.map((clue, i) =>
                `<div class="clue-item"><span class="clue-num">${i + 1}</span>${escapeHtml(clue)}</div>`
            ).join('');
        } else {
            container.innerHTML = '<p class="no-char">暂无线索</p>';
        }
    } catch (e) {}
}

// ========== Inventory ==========

function updateInventoryPanel() {
    const container = document.getElementById('inventory-info');
    if (!currentCharacter || !currentCharacter.inventory || currentCharacter.inventory.length === 0) {
        container.innerHTML = '<p class="no-char">暂无物品</p>';
        return;
    }
    const items = currentCharacter.inventory;
    container.innerHTML = `<div class="inv-list">${
        items.map(item => `
            <div class="inv-item" data-name="${escapeHtml(item.name)}">
                <span class="inv-item-name" title="${escapeHtml(item.description || item.name)}">${escapeHtml(item.name)}</span>
                <span class="inv-item-qty">${item.quantity > 1 ? 'x' + escapeHtml(item.quantity) : ''}</span>
                <button class="inv-item-del" data-name="${escapeHtml(item.name)}" title="丢弃">&times;</button>
            </div>
        `).join('')
    }</div>`;

    container.querySelectorAll('.inv-item-del').forEach(btn => {
        btn.addEventListener('click', async () => {
            const name = btn.dataset.name;
            if (!currentCharacter || !currentCharacter.id) return;
            try {
                const response = await apiFetch(`/api/characters/${currentCharacter.id}/inventory/${encodeURIComponent(name)}`, {
                    method: 'DELETE',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ quantity: 1 }),
                });
                const data = await response.json();
                currentCharacter.inventory = data.inventory;
                updateInventoryPanel();
            } catch (e) {}
        });
    });
}

document.getElementById('btn-inv-add').addEventListener('click', async () => {
    const nameInput = document.getElementById('inv-add-name');
    const qtyInput = document.getElementById('inv-add-qty');
    const name = nameInput.value.trim();
    if (!name || !currentCharacter || !currentCharacter.id) return;
    const qty = parseInt(qtyInput.value) || 1;
    try {
        const response = await apiFetch(`/api/characters/${currentCharacter.id}/inventory`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ name, quantity: qty }),
        });
        const data = await response.json();
        currentCharacter.inventory = data.inventory;
        updateInventoryPanel();
        nameInput.value = '';
        qtyInput.value = '1';
    } catch (e) {}
});

// Enter key on inventory input
document.getElementById('inv-add-name').addEventListener('keydown', (e) => {
    if (e.key === 'Enter') {
        e.preventDefault();
        document.getElementById('btn-inv-add').click();
    }
});
document.getElementById('inv-add-qty').addEventListener('keydown', (e) => {
    if (e.key === 'Enter') {
        e.preventDefault();
        document.getElementById('btn-inv-add').click();
    }
});

// ========== Save/Load ==========

document.getElementById('btn-save').addEventListener('click', () => {
    openModal('modal-save');
});

document.getElementById('btn-confirm-save').addEventListener('click', async () => {
    const name = document.getElementById('save-name').value || '未命名存档';
    try {
        const response = await fetch(API_BASE + '/api/session/save', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                name,
                character_id: currentCharacter?.id || null,
            }),
        });
        const data = await response.json();
        showToast(`存档成功！ID: ${data.id}`, 'success');
        closeModal('modal-save');
    } catch (error) {
        showToast('存档失败: ' + error.message, 'error');
    }
});

document.getElementById('btn-load').addEventListener('click', async () => {
    openModal('modal-load');
    await loadSaveList();
});

async function loadSaveList() {
    const container = document.getElementById('save-list');
    try {
        const response = await apiFetch('/api/sessions');
        const sessions = await response.json();

        if (sessions.length === 0) {
            container.innerHTML = '<p style="color:var(--text-dim)">暂无存档</p>';
            return;
        }

        container.innerHTML = sessions.map(s => `
            <div class="save-item" data-id="${s.id}">
                <div class="save-item-info">
                    <div class="save-item-name">${escapeHtml(s.name)}</div>
                    <div class="save-item-date">${escapeHtml(new Date(s.created_at).toLocaleString())}</div>
                </div>
                <button class="save-item-delete" data-id="${s.id}">删除</button>
            </div>
        `).join('');

        // Click to load
        container.querySelectorAll('.save-item').forEach(item => {
            item.addEventListener('click', async (e) => {
                if (e.target.classList.contains('save-item-delete')) return;
                const sessionId = item.dataset.id;
                try {
                    const response = await apiFetch('/api/session/load', {
                        method: 'POST',
                        headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify({ session_id: parseInt(sessionId) }),
                    });
                    const data = await response.json();
                    if (data.character) {
                        currentCharacter = data.character;
                        updateCharacterPanel();
                    } else {
                        addMessage('存档未包含角色数据', 'system');
                    }
                    restoreChatFromMessages(data.session.keeper_state.messages || []);
                    updateQuestPanel();
                    updateCluesPanel();
                    closeModal('modal-load');
                } catch (error) {
                    showToast('读档失败: ' + error.message, 'error');
                }
            });
        });

        // Delete buttons
        container.querySelectorAll('.save-item-delete').forEach(btn => {
            btn.addEventListener('click', async (e) => {
                e.stopPropagation();
                if (!await showConfirm('确定删除此存档？')) return;
                const sessionId = btn.dataset.id;
                try {
                    await fetch(API_BASE + `/api/sessions/${sessionId}`, { method: 'DELETE' });
                    await loadSaveList();
                } catch (error) {
                    showToast('删除失败', 'error');
                }
            });
        });
    } catch (e) {
        container.innerHTML = '<p style="color:var(--danger)">加载失败</p>';
    }
}

// ========== Character & Module Management ==========

document.getElementById('btn-manage-chars').addEventListener('click', async () => {
    openModal('modal-manage-chars');
    await loadManageCharsList();
});

document.getElementById('btn-manage-modules').addEventListener('click', async () => {
    openModal('modal-manage-modules');
    await loadManageModulesList();
});

document.getElementById('btn-settings').addEventListener('click', async () => {
    openModal('modal-settings');
    try {
        const res = await fetch(API_BASE + '/api/config');
        const cfg = await res.json();
        document.getElementById('cfg-api-key').value = cfg.DEEPSEEK_API_KEY || '';
        document.getElementById('cfg-base-url').value = cfg.DEEPSEEK_BASE_URL || '';
        document.getElementById('cfg-model').value = cfg.DEEPSEEK_MODEL || '';
        document.getElementById('cfg-action-suggestions').checked = ['1', 'true', 'yes', 'on'].includes(String(cfg.ENABLE_ACTION_SUGGESTIONS || '').toLowerCase());
    } catch (e) {
        showToast('加载设置失败', 'error');
    }
});

document.getElementById('btn-save-settings').addEventListener('click', async () => {
    const cfg = {
        DEEPSEEK_API_KEY: document.getElementById('cfg-api-key').value.trim(),
        DEEPSEEK_BASE_URL: document.getElementById('cfg-base-url').value.trim(),
        DEEPSEEK_MODEL: document.getElementById('cfg-model').value.trim(),
        ENABLE_ACTION_SUGGESTIONS: document.getElementById('cfg-action-suggestions').checked ? 'true' : 'false',
    };
    try {
        const res = await fetch(API_BASE + '/api/config', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(cfg),
        });
        const data = await res.json();
        if (data.ok) {
            showToast('设置已保存', 'success');
            closeModal('modal-settings');
        } else {
            showToast('保存失败', 'error');
        }
    } catch (e) {
        showToast('保存设置失败: ' + e.message, 'error');
    }
});

async function loadManageCharsList() {
    const container = document.getElementById('manage-chars-list');
    try {
        const res = await apiFetch('/api/characters');
        const chars = await res.json();
        if (!chars.length) {
            container.innerHTML = '<div class="manage-empty">暂无角色</div>';
            return;
        }
        container.innerHTML = chars.map(c => `
            <div class="manage-item" data-id="${c.id}">
                <div class="manage-item-header">
                    <span class="manage-item-title">${escapeHtml(c.name)}</span>
                    <span class="manage-item-meta">${escapeHtml(c.created_at || '')}</span>
                </div>
                <div class="manage-item-actions">
                    <button class="manage-btn js-edit-char" data-id="${escapeHtml(c.id)}">编辑</button>
                    <button class="manage-btn danger js-delete-char" data-id="${escapeHtml(c.id)}">删除</button>
                </div>
            </div>
        `).join('');
        container.querySelectorAll('.js-edit-char').forEach(btn => {
            btn.addEventListener('click', () => editCharFromManage(parseInt(btn.dataset.id)));
        });
        container.querySelectorAll('.js-delete-char').forEach(btn => {
            btn.addEventListener('click', () => deleteCharFromManage(parseInt(btn.dataset.id)));
        });
    } catch (e) {
        container.innerHTML = '<div class="manage-empty">加载失败</div>';
    }
}

async function editCharFromManage(charId) {
    try {
        const res = await apiFetch(`/api/characters/${charId}`);
        const char = await res.json();
        if (char.error) { showToast(char.error, 'error'); return; }
        closeModal('modal-manage-chars');
        currentCharacter = char;
        currentCharacter.id = charId;
        document.getElementById('btn-character').click();
    } catch (e) {
        showToast('加载角色失败', 'error');
    }
}

async function deleteCharFromManage(charId) {
    if (!await showConfirm('确定删除此角色？')) return;
    try {
        await fetch(API_BASE + `/api/characters/${charId}`, { method: 'DELETE' });
        if (currentCharacter && currentCharacter.id === charId) {
            currentCharacter = null;
            updateCharacterPanel();
        }
        await loadManageCharsList();
    } catch (e) {
        showToast('删除失败', 'error');
    }
}

async function loadManageModulesList() {
    const container = document.getElementById('manage-modules-list');
    try {
        const res = await apiFetch('/api/modules');
        const modules = await res.json();
        if (!modules.length) {
            container.innerHTML = '<div class="manage-empty">暂无模组</div>';
            return;
        }
        container.innerHTML = modules.map(m => `
            <div class="manage-item" data-id="${escapeHtml(m.id)}">
                <div class="manage-item-header">
                    <span class="manage-item-title">${escapeHtml(m.name)}</span>
                    <span class="manage-item-meta">${escapeHtml(moduleSourceLabel(m.source_kind))} · ${escapeHtml(m.era || '')}${m.location ? ' · ' + escapeHtml(m.location) : ''}</span>
                </div>
                ${renderModuleReviewBadge(m.review)}
                <div class="manage-item-desc">${escapeHtml(m.summary || '')}</div>
                <div class="manage-item-actions">
                    <button class="manage-btn js-view-module" data-id="${escapeHtml(m.id)}">详情</button>
                    <button class="manage-btn js-review-module" data-id="${escapeHtml(m.id)}">Review</button>
                    ${m.review && m.review.status === 'needs_fix' ? `<button class="manage-btn js-apply-review" data-id="${escapeHtml(m.id)}">一键修复</button>` : ''}
                    <button class="manage-btn js-reindex-module" data-id="${escapeHtml(m.id)}">重建索引</button>
                    <button class="manage-btn danger js-delete-module" data-id="${escapeHtml(m.id)}">删除</button>
                </div>
            </div>
        `).join('');
        container.querySelectorAll('.js-view-module').forEach(btn => {
            btn.addEventListener('click', () => viewModuleDetails(btn.dataset.id));
        });
        container.querySelectorAll('.js-review-module').forEach(btn => {
            btn.addEventListener('click', () => reviewModuleFromManage(btn.dataset.id));
        });
        container.querySelectorAll('.js-apply-review').forEach(btn => {
            btn.addEventListener('click', () => applyModuleReviewFixes(btn.dataset.id));
        });
        container.querySelectorAll('.js-reindex-module').forEach(btn => {
            btn.addEventListener('click', () => reindexModule(btn.dataset.id));
        });
        container.querySelectorAll('.js-delete-module').forEach(btn => {
            btn.addEventListener('click', () => deleteModuleFromManage(btn.dataset.id));
        });
    } catch (e) {
        container.innerHTML = '<div class="manage-empty">加载失败</div>';
    }
}

function renderModuleReviewBadge(review) {
    if (!review || review.score === undefined) {
        return '<div class="module-review-badge muted">未评审</div>';
    }
    const score = Number(review.score) || 0;
    const cls = score >= 80 ? 'ready' : score >= 55 ? 'warn' : 'bad';
    const issueCount = (review.issues || []).length;
    return `<div class="module-review-badge ${cls}">Review ${score}/100 · ${issueCount} 个问题</div>`;
}

function moduleSourceLabel(sourceKind) {
    return {
        ai_generated: 'AI生成',
        text_import: '文本导入',
        json_import: 'JSON导入',
        legacy_json: '旧版迁移',
    }[sourceKind] || '模组包';
}

async function viewModuleDetails(moduleId) {
    try {
        const res = await apiFetch(`/api/modules/${moduleId}`);
        const data = await res.json();
        const manifest = data.manifest || {};
        const structured = data.structured || {};
        const entities = data.entities || {};
        const review = data.review || {};
        const detail = [
            `名称: ${manifest.name || moduleId}`,
            `来源: ${moduleSourceLabel(manifest.source_kind)}`,
            `时代: ${manifest.era || ''}`,
            `分块数: ${data.chunk_count || 0}`,
            `Review: ${review.score ?? '未评审'}/100 (${review.status || 'unknown'})`,
            '',
            `概要: ${structured.summary || manifest.summary || '无'}`,
            `NPC: ${(entities.npcs || []).length}`,
            `地点/场景: ${(entities.locations || []).length}`,
            `线索: ${(entities.clues || []).length}`,
            `怪物: ${(entities.monsters || []).length}`,
        ].join('\n');
        addMessage(detail, 'system');
        showToast('模组详情已输出到日志', 'info');
    } catch (e) {
        showToast('加载模组详情失败: ' + e.message, 'error');
    }
}

async function reviewModuleFromManage(moduleId) {
    try {
        const res = await apiFetch(`/api/modules/${moduleId}/review`, { method: 'POST' });
        const data = await res.json();
        const review = data.review || {};
        const issues = (review.issues || []).map(issue =>
            `- [${issue.severity}] ${issue.code}: ${issue.message}`
        ).join('\n') || '无明显问题';
        addMessage(`模组 Review: ${moduleId}\n评分: ${review.score}/100\n状态: ${review.status}\n\n${issues}`, 'system');
        await loadManageModulesList();
    } catch (e) {
        showToast('Review失败: ' + e.message, 'error');
    }
}

async function applyModuleReviewFixes(moduleId) {
    try {
        const res = await apiFetch(`/api/modules/${moduleId}/apply-review-fixes`, { method: 'POST' });
        const data = await res.json();
        showToast(`已应用自动修复，当前评分 ${data.review?.score ?? '未知'}/100`, 'success');
        await loadManageModulesList();
    } catch (e) {
        showToast('自动修复失败: ' + e.message, 'error');
    }
}

async function reindexModule(moduleId) {
    try {
        const res = await apiFetch(`/api/modules/${moduleId}/reindex`, { method: 'POST' });
        const data = await res.json();
        showToast(`索引已重建：${data.chunk_count || 0} 个片段`, 'success');
        await loadManageModulesList();
    } catch (e) {
        showToast('重建索引失败: ' + e.message, 'error');
    }
}

async function deleteModuleFromManage(moduleId) {
    if (!await showConfirm('确定删除此模组？')) return;
    try {
        await apiFetch(`/api/modules/${moduleId}`, { method: 'DELETE' });
        await loadManageModulesList();
    } catch (e) {
        showToast('删除失败', 'error');
    }
}

document.getElementById('btn-open-import-text').addEventListener('click', () => {
    openModal('modal-import-text-module');
});

function readFileAsBase64(file) {
    return new Promise((resolve, reject) => {
        const reader = new FileReader();
        reader.onload = () => {
            const result = String(reader.result || '');
            resolve(result.includes(',') ? result.split(',')[1] : result);
        };
        reader.onerror = () => reject(reader.error || new Error('文件读取失败'));
        reader.readAsDataURL(file);
    });
}

document.getElementById('btn-extract-pdf').addEventListener('click', async () => {
    const fileInput = document.getElementById('import-module-pdf');
    const status = document.getElementById('pdf-import-status');
    const file = fileInput.files && fileInput.files[0];
    if (!file) {
        showToast('请先选择 PDF 文件', 'warning');
        return;
    }
    try {
        status.textContent = '正在提取 PDF 文字...';
        const pdfBase64 = await readFileAsBase64(file);
        const res = await apiFetch('/api/modules/extract-pdf', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ filename: file.name, pdf_base64: pdfBase64 }),
        });
        const data = await res.json();
        document.getElementById('import-module-text').value = data.source_text || '';
        if (!document.getElementById('import-module-name').value.trim()) {
            document.getElementById('import-module-name').value = file.name.replace(/\.pdf$/i, '');
        }
        status.textContent = `已提取 ${data.char_count || 0} 个字符，可继续点击导入。`;
    } catch (e) {
        status.textContent = '';
        showToast('PDF提取失败: ' + e.message, 'error');
    }
});

document.getElementById('btn-confirm-import-text').addEventListener('click', async () => {
    const name = document.getElementById('import-module-name').value.trim();
    const era = document.getElementById('import-module-era').value.trim() || '1920s';
    const sourceText = document.getElementById('import-module-text').value.trim();
    if (!name || !sourceText) {
        showToast('请填写模组名称和正文', 'warning');
        return;
    }
    try {
        const res = await apiFetch('/api/modules/import-text', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ name, era, source_text: sourceText }),
        });
        const data = await res.json();
        showToast(`导入成功：${data.chunk_count || 0} 个片段`, 'success');
        closeModal('modal-import-text-module');
        document.getElementById('import-module-name').value = '';
        document.getElementById('import-module-text').value = '';
        document.getElementById('import-module-pdf').value = '';
        document.getElementById('pdf-import-status').textContent = '';
        await loadManageModulesList();
        await loadScenarios();
    } catch (e) {
        showToast('导入失败: ' + e.message, 'error');
    }
});

// ========== Dice ==========

document.getElementById('btn-dice').addEventListener('click', () => {
    openModal('modal-dice');
});

document.querySelectorAll('.dice-btn').forEach(btn => {
    btn.addEventListener('click', async () => {
        await rollDice(btn.dataset.dice);
    });
});

document.getElementById('btn-roll-custom').addEventListener('click', async () => {
    const expr = document.getElementById('dice-expr').value.trim();
    if (expr) await rollDice(expr);
});

// Sound toggle
document.getElementById('btn-sound').addEventListener('click', () => {
    SoundManager.enabled = !SoundManager.enabled;
    document.getElementById('btn-sound').textContent = SoundManager.enabled ? '🔊' : '🔇';
});

async function rollDice(expression) {
    try {
        const response = await fetch(API_BASE + '/api/dice/roll', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ expression }),
        });
        const data = await response.json();
        document.getElementById('dice-result').textContent = data.detail;
        addDiceResult(`${expression}: ${data.detail}`);
    } catch (e) {
        document.getElementById('dice-result').textContent = '骰点失败';
    }
}

// ========== Random Scenario Generation ==========

document.getElementById('btn-toggle-generate').addEventListener('click', () => {
    const params = document.getElementById('generate-params');
    const btn = document.getElementById('btn-toggle-generate');
    if (params.style.display === 'none') {
        params.style.display = 'block';
        btn.textContent = '收起生成面板';
    } else {
        params.style.display = 'none';
        btn.textContent = '随机生成模组';
    }
});

document.getElementById('btn-generate').addEventListener('click', async () => {
    const btn = document.getElementById('btn-generate');
    const status = document.getElementById('gen-status');
    btn.disabled = true;
    btn.textContent = '生成中...';
    status.textContent = '正在调用LLM生成模组，请稍候（约30-60秒）';
    status.style.color = 'var(--accent)';

    try {
        const response = await fetch(API_BASE + '/api/scenarios/generate', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                theme: document.getElementById('gen-theme').value,
                era: document.getElementById('gen-era').value,
                location: document.getElementById('gen-location').value,
                difficulty: document.getElementById('gen-difficulty').value,
                description: document.getElementById('gen-description').value,
            }),
        });
        const data = await response.json();
        if (data.error) {
            status.textContent = '生成失败: ' + data.error;
            status.style.color = 'var(--danger)';
        } else {
            status.textContent = `生成成功: ${data.name}！已添加到模组列表`;
            status.style.color = 'var(--success)';
            await loadScenarios();
            document.getElementById('select-scenario').value = data.id;
        }
    } catch (error) {
        status.textContent = '生成失败: ' + error.message;
        status.style.color = 'var(--danger)';
    }

    btn.disabled = false;
    btn.textContent = '生成模组';
});

// ========== GM Console ==========

document.getElementById('btn-gm').addEventListener('click', async () => {
    openModal('modal-gm');
    await loadGMData();
});

// GM tab switching
document.querySelectorAll('.gm-tab-btn').forEach(btn => {
    btn.addEventListener('click', () => {
        document.querySelectorAll('.gm-tab-btn').forEach(b => b.classList.remove('active'));
        document.querySelectorAll('.gm-tab-content').forEach(c => c.style.display = 'none');
        btn.classList.add('active');
        document.getElementById(btn.dataset.tab).style.display = 'block';
    });
});

async function loadGMData() {
    try {
        const response = await apiFetch('/api/gm/state');
        const data = await response.json();

        // Tab 1: Character stats
        if (data.character) {
            const c = data.character;
            document.getElementById('gm-hp').value = c.hp;
            document.getElementById('gm-max-hp').textContent = c.max_hp;
            document.getElementById('gm-mp').value = c.mp;
            document.getElementById('gm-max-mp').textContent = c.max_mp;
            document.getElementById('gm-san').value = c.san;
            document.getElementById('gm-max-san').textContent = c.max_san;
            document.getElementById('gm-luck').value = c.luck;

            const attrs = [
                ['str', 'STR', c.str_], ['con', 'CON', c.con], ['siz', 'SIZ', c.siz], ['dex', 'DEX', c.dex],
                ['app', 'APP', c.app], ['int', 'INT', c.int_], ['pow', 'POW', c.pow], ['edu', 'EDU', c.edu],
            ];
            document.getElementById('gm-attrs-grid').innerHTML = attrs.map(([key, label, val]) => `
                <div class="attr-item">
                    <label>${escapeHtml(label)}</label>
                    <input type="number" id="gm-attr-${escapeHtml(key)}" value="${escapeHtml(val)}" min="15" max="99">
                </div>
            `).join('');

            const skills = Object.values(c.skills).filter(s => s.total > 0).sort((a, b) => b.total - a.total);
            document.getElementById('gm-skills-grid').innerHTML = skills.map(s => `
                <div class="skill-item">
                    <label title="${escapeHtml(s.name)}">${escapeHtml(s.name)}</label>
                    <input type="number" class="gm-skill-input" data-skill="${escapeHtml(s.name)}" value="${escapeHtml(s.total)}" min="0" max="99">
                </div>
            `).join('');
        }

        // Tab 2: Game state
        const keeper = data.keeper;
        document.getElementById('gm-msg-stats').innerHTML = `
            总消息: ${keeper.total_messages} |
            用户: ${keeper.message_counts.user || 0} |
            KP: ${keeper.message_counts.assistant || 0} |
            系统: ${keeper.message_counts.system || 0} |
            工具: ${keeper.message_counts.tool || 0}
        `;

        const cluesDiv = document.getElementById('gm-clues-list');
        if (data.clues.length === 0) {
            cluesDiv.innerHTML = '<p style="color:var(--text-muted);font-size:12px">暂无线索</p>';
        } else {
            cluesDiv.innerHTML = data.clues.map((c, i) => `
                <div style="display:flex;justify-content:space-between;align-items:center;padding:4px 8px;background:var(--bg-dark);border-radius:4px;margin-bottom:4px;font-size:12px">
                    <span style="color:var(--text-dim)">${i + 1}. ${escapeHtml(c)}</span>
                    <button class="gm-rmclue-btn" data-index="${i}" style="background:none;border:none;color:var(--text-muted);cursor:pointer;font-size:14px">&times;</button>
                </div>
            `).join('');
            cluesDiv.querySelectorAll('.gm-rmclue-btn').forEach(btn => {
                btn.addEventListener('click', async () => {
                    await fetch(API_BASE + '/api/command', {
                        method: 'POST',
                        headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify({ command: 'rmclue', args: [btn.dataset.index] }),
                    });
                    await loadGMData();
                });
            });
        }

        const npcsDiv = document.getElementById('gm-npcs-list');
        const npcEntries = Object.entries(data.npc_states);
        if (npcEntries.length === 0) {
            npcsDiv.innerHTML = '<p style="color:var(--text-muted);font-size:12px">暂无NPC记录</p>';
        } else {
            npcsDiv.innerHTML = npcEntries.map(([name, state]) => `
                <div style="padding:4px 8px;background:var(--bg-dark);border-radius:4px;margin-bottom:4px;font-size:12px">
                    <span style="color:var(--accent);font-weight:600">${escapeHtml(name)}</span>:
                    <span style="color:var(--text-dim)">${escapeHtml(JSON.stringify(state))}</span>
                </div>
            `).join('');
        }
    } catch (e) {
        console.error('GM data load failed:', e);
    }
}

// GM save character changes
document.getElementById('gm-save-char').addEventListener('click', async () => {
    const stats = {
        hp: parseInt(document.getElementById('gm-hp').value),
        mp: parseInt(document.getElementById('gm-mp').value),
        san: parseInt(document.getElementById('gm-san').value),
        luck: parseInt(document.getElementById('gm-luck').value),
        str: parseInt(document.getElementById('gm-attr-str').value),
        con: parseInt(document.getElementById('gm-attr-con').value),
        siz: parseInt(document.getElementById('gm-attr-siz').value),
        dex: parseInt(document.getElementById('gm-attr-dex').value),
        app: parseInt(document.getElementById('gm-attr-app').value),
        int: parseInt(document.getElementById('gm-attr-int').value),
        pow: parseInt(document.getElementById('gm-attr-pow').value),
        edu: parseInt(document.getElementById('gm-attr-edu').value),
        skills: {},
    };
    document.querySelectorAll('.gm-skill-input').forEach(input => {
        stats.skills[input.dataset.skill] = parseInt(input.value);
    });

    try {
        const response = await fetch(API_BASE + '/api/gm/set-stats', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(stats),
        });
        const data = await response.json();
        if (data.ok) {
            currentCharacter = data.character;
            updateCharacterPanel();
            addMessage('GM: 角色数据已更新', 'system');
        }
    } catch (e) {
        addMessage('GM: 保存失败 - ' + e.message, 'system');
    }
});

// GM heal button
document.getElementById('gm-heal-btn').addEventListener('click', () => {
    const maxHp = document.getElementById('gm-max-hp').textContent;
    const maxMp = document.getElementById('gm-max-mp').textContent;
    const maxSan = document.getElementById('gm-max-san').textContent;
    document.getElementById('gm-hp').value = maxHp;
    document.getElementById('gm-mp').value = maxMp;
    document.getElementById('gm-san').value = maxSan;
});

// GM inject message
document.getElementById('gm-inject-btn').addEventListener('click', async () => {
    const text = document.getElementById('gm-inject-text').value.trim();
    if (!text) return;
    await fetch(API_BASE + '/api/command', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ command: 'inject', args: text.split(/\s+/) }),
    });
    addMessage(`[GM注入] ${text}`, 'system');
    document.getElementById('gm-inject-text').value = '';
});

// GM force check result
document.getElementById('gm-force-btn').addEventListener('click', async () => {
    const skill = document.getElementById('gm-force-skill').value.trim();
    const result = document.getElementById('gm-force-result').value;
    if (!skill) return;
    const resultLabels = {
        critical: '大成功', extreme: '极难成功', hard: '困难成功',
        normal: '普通成功', failure: '失败', fumble: '大失败',
    };
    await fetch(API_BASE + '/api/session/dice-result', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ result: `[强制]${skill}检定: ${resultLabels[result]}（GM强制）` }),
    });
    addDiceResult(`${skill}: ${resultLabels[result]}（GM强制）`);
    document.getElementById('gm-force-skill').value = '';
});

// GM clear messages
document.getElementById('gm-clear-msgs').addEventListener('click', async () => {
    if (!await showConfirm('确定清空对话历史？系统提示将保留。')) return;
    await fetch(API_BASE + '/api/session/dice-result', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ result: '[系统] 对话历史已被GM清空' }),
    });
    chatMessages.innerHTML = '';
    addMessage('对话历史已清空（系统提示保留）', 'system');
});

restoreCurrentSession();
