# AI Code Reviewer

Full-stack приложение для AI code review и архитектурного анализа GitLab-репозиториев с использованием Claude API.

## Технологический стек

- **Backend**: Python 3.12+, FastAPI, SQLAlchemy 2.x async, PostgreSQL 15
- **AI**: Anthropic Claude API
- **Frontend**: Jinja2 templates, Tailwind CSS, marked.js
- **Infrastructure**: Docker, Docker Compose

## Быстрый старт

1. Скопируйте файл конфигурации:
```bash
cp .env .env
```

2. Заполните переменные окружения в `.env`:
   - `ANTHROPIC_API_KEY` - ваш API ключ от Anthropic
   - `GITLAB_TOKEN` - токен доступа к GitLab
   - `GITLAB_URL` - URL вашего GitLab инстанса

3. Запустите приложение:
```bash
docker-compose up --build
```

4. Откройте в браузере: http://localhost:8000

## Функциональность

### Режимы анализа

- **Architecture**: Анализ архитектуры проекта по файловому дереву и ключевым файлам
- **MR Review**: Детальный код-ревью merge request с проверкой безопасности, производительности и стиля

### Кастомизация промптов

Приложение поддерживает дополнительные правила и инструкции через MD файлы:

1. **Системные правила** (`backend/prompts/*.md`) - автоматически добавляются к системным промптам Claude:
   - `custom_rules.md` - кастомные правила проекта (применяются ко всем режимам)
   - `architecture-review-prompt.md` - детальные инструкции по архитектурному анализу

2. **Правила из репозитория** - MD файлы из папки `prompts/` анализируемого репозитория автоматически включаются в контекст анализа

### Возможности

- Клонирование и обновление репозиториев из GitLab
- Анализ различных веток и MR
- Сохранение истории анализов
- Повторный запуск анализов
- Веб-интерфейс для управления и просмотра результатов
- REST API для интеграции

## API Endpoints

### Web Interface
- `GET /` - Список всех анализов
- `GET /runs/new` - Форма создания нового анализа
- `POST /runs` - Создание и запуск анализа
- `GET /runs/{id}` - Просмотр результатов анализа
- `POST /runs/{id}/rerun` - Повторный запуск анализа

### REST API
- `GET /api/health` - Проверка состояния сервиса
- `GET /api/runs` - Список анализов (JSON)
- `GET /api/runs/{id}` - Данные анализа (JSON)
- `POST /api/runs/{id}/rerun` - Повторный запуск (JSON)

## Архитектура

```
backend/
├── main.py              # FastAPI приложение
├── database.py          # Настройка БД
├── models.py            # SQLAlchemy модели
├── schemas.py           # Pydantic схемы
├── config.py            # Конфигурация
├── routers/             # HTTP роутеры
├── services/            # Бизнес-логика
├── prompts/             # Системные промпты для Claude
└── templates/           # Jinja2 шаблоны
```

## Требования

- Docker и Docker Compose
- Anthropic API ключ
- GitLab токен доступа
- Минимум 2GB RAM для контейнеров