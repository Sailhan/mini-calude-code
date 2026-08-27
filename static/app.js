const chatContainer = document.getElementById('chat-container');
const messageInput = document.getElementById('message-input');
const sendBtn = document.getElementById('send-btn');

function addMessage(content, isUser = false) {
    const div = document.createElement('div');
    div.className = `message ${isUser ? 'user-message' : 'assistant-message'}`;
    div.innerHTML = content;
    chatContainer.appendChild(div);
    chatContainer.scrollTop = chatContainer.scrollHeight;
}

function escapeHtml(text) {
    const div = document.createElement('div');
    div.textContent = text;
    return div.innerHTML;
}

sendBtn.addEventListener('click', sendMessage);
messageInput.addEventListener('keypress', (e) => {
    if (e.key === 'Enter') sendMessage();
});

async function sendMessage() {
    const text = messageInput.value.trim();
    if (!text) return;

    addMessage(text, true);
    messageInput.value = '';
    sendBtn.disabled = true;

    try {
        const response = await fetch('/chat', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ message: text })
        });

        const reader = response.body.getReader();
        const decoder = new TextDecoder();

        let thinking = '';
        let content = '';
        let toolCalls = [];

        while (true) {
            const { done, value } = await reader.read();
            if (done) break;

            const chunk = decoder.decode(value);
            const lines = chunk.split('\n');

            for (const line of lines) {
                if (!line.startsWith('data: ')) continue;
                const data = JSON.parse(line.slice(6));

                if (data.type === 'thinking') {
                    thinking += data.content;
                    updateAssistantMessage(thinking, content, toolCalls, false);
                } else if (data.type === 'content') {
                    content += data.content;
                    updateAssistantMessage(thinking, content, toolCalls, true);
                } else if (data.type === 'tool_call') {
                    toolCalls.push(data.tool);
                    updateAssistantMessage(thinking, content, toolCalls, true);
                } else if (data.type === 'done') {
                    sendBtn.disabled = false;
                }
            }
        }
    } catch (error) {
        addMessage(`错误: ${error.message}`, false);
        sendBtn.disabled = false;
    }
}

function updateAssistantMessage(thinking, content, toolCalls, showContent) {
    let html = '';

    if (thinking && !showContent) {
        html += `<div class="thinking">💭 思考中...<br>${escapeHtml(thinking)}</div>`;
    }

    if (showContent && content) {
        if (thinking) {
            html += `<div class="thinking">💭 思考完成</div>`;
        }
        html += formatContent(content);
    }

    if (toolCalls.length > 0) {
        for (const tc of toolCalls) {
            html += `<div class="tool-call">${tc.icon} ${tc.name} ${tc.summary}</div>`;
        }
    }

    const lastMsg = chatContainer.lastElementChild;
    if (lastMsg && !lastMsg.classList.contains('user-message')) {
        lastMsg.innerHTML = html;
    } else {
        addMessage(html, false);
    }

    chatContainer.scrollTop = chatContainer.scrollHeight;
}

function formatContent(text) {
    return escapeHtml(text)
        .replace(/`([^`]+)`/g, '<code>$1</code>')
        .replace(/\n/g, '<br>');
}

messageInput.focus();