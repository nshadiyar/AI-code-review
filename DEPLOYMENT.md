# Развертывание AI Code Reviewer

## Предварительные требования

- Docker и Docker Compose
- Anthropic API ключ
- GitLab токен доступа

## Пошаговое развертывание

### 1. Настройка переменных окружения

```bash
cd ai-code-reviewer
cp .env .env
```

Отредактируйте `.env` файл:

```env
POSTGRES_DB=codereview
POSTGRES_USER=postgres
POSTGRES_PASSWORD=your_secure_password_here
DATABASE_URL=postgresql+asyncpg://postgres:your_secure_password_here@db:5432/codereview
ANTHROPIC_API_KEY=sk-ant-your_anthropic_api_key_here
GITLAB_TOKEN=glpat-your_gitlab_token_here
GITLAB_URL=https://gitlab.com
REPOS_BASE_PATH=/repos
```

### 2. Запуск приложения

```bash
docker-compose up --build
```

Первый запуск может занять несколько минут для загрузки образов и сборки.

### 3. Проверка работоспособности

1. Откройте браузер: http://localhost:8000
2. Проверьте API: http://localhost:8000/api/health

Должен вернуться JSON: `{"status": "ok"}`

### 4. Создание первого анализа

1. Перейдите на http://localhost:8000/runs/new
2. Заполните форму:
   - **Репозиторий**: `group/project` (например, `gitlab-org/gitlab`)
   - **Локальный путь**: `/repos/myproject`
   - **Ветка**: `main` (или нужная ветка)
   - **Тип анализа**: Архитектурный анализ или MR Review
   - **Модель**: Claude 3.5 Sonnet (рекомендуется)

3. Нажмите "Запустить анализ"
4. Дождитесь завершения (статус изменится на "Завершен")
5. Просмотрите результаты

## Мониторинг и логи

### Просмотр логов

```bash
# Все сервисы
docker-compose logs -f

# Только приложение
docker-compose logs -f app

# Только база данных
docker-compose logs -f db
```

### Проверка статуса контейнеров

```bash
docker-compose ps
```

### Подключение к базе данных

```bash
docker-compose exec db psql -U postgres -d codereview
```

## Остановка и очистка

### Остановка сервисов

```bash
docker-compose down
```

### Полная очистка (включая данные)

```bash
docker-compose down -v
docker system prune -f
```

## Troubleshooting

### Проблема: Не удается клонировать репозиторий

**Решение**: Проверьте GitLab токен и права доступа к репозиторию.

### Проблема: Ошибка Claude API

**Решение**: 
1. Проверьте правильность API ключа
2. Убедитесь, что у вас есть кредиты на аккаунте Anthropic
3. Проверьте лимиты API

### Проблема: Контейнер app не запускается

**Решение**:
1. Проверьте логи: `docker-compose logs app`
2. Убедитесь, что база данных готова: `docker-compose logs db`
3. Проверьте переменные окружения в `.env`

### Проблема: Долгое выполнение анализа

**Решение**:
1. Проверьте размер репозитория (большие репозитории требуют больше времени)
2. Убедитесь, что репозиторий доступен
3. Проверьте логи на наличие ошибок

## Производственное развертывание

Для production рекомендуется:

1. **Использовать внешнюю базу данных PostgreSQL**
2. **Настроить reverse proxy (nginx)**
3. **Включить HTTPS**
4. **Настроить мониторинг и алерты**
5. **Регулярное резервное копирование БД**
6. **Ограничить доступ к API**

### Пример nginx конфигурации

```nginx
server {
    listen 80;
    server_name your-domain.com;
    
    location / {
        proxy_pass http://localhost:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }
}
```

### Пример systemd сервиса

```ini
[Unit]
Description=AI Code Reviewer
Requires=docker.service
After=docker.service

[Service]
Type=oneshot
RemainAfterExit=yes
WorkingDirectory=/path/to/ai-code-reviewer
ExecStart=/usr/bin/docker-compose up -d
ExecStop=/usr/bin/docker-compose down
TimeoutStartSec=0

[Install]
WantedBy=multi-user.target
```