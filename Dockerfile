FROM node:22-alpine

# Системные инструменты, Python, sudo и библиотеки совместимости.
# ripgrep — ускоряет файловые инструменты Gemini CLI.
RUN apk add --no-cache git bash curl jq python3 build-base sudo gcompat ripgrep

# Виртуальное окружение Python (внутри него pip доступен автоматически)
RUN python3 -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

# Graphify + openai (клиент к Gemini) + mcp (MCP-серверы graphify и Gemini для Claude Code)
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir graphifyy openai mcp

WORKDIR /workspace

# Claude Code + официальный Gemini CLI (полный доступ к Gemini: веб-поиск,
# Workspace-расширения, MCP, мультимодальность). Аутентификация — по GEMINI_API_KEY.
RUN npm install -g --unsafe-perm --allow-root @anthropic-ai/claude-code @google/gemini-cli

# Пользователь node (UID 1000) + sudo без пароля
RUN echo "node ALL=(ALL) NOPASSWD:ALL" >> /etc/sudoers && \
    chown -R node:node /workspace

USER node

# Конфиги Claude и Gemini (skills, память, OAuth, настройки) живут в файлах
# проекта (.runtime/) и монтируются через docker-compose — см. docker-compose.yaml.
# Запуск контейнера и фикс прав на bind-mount каталоги задаются там же в `command`.
CMD ["claude", "--dangerously-skip-permissions"]
