# 🚀 Быстрый старт AI Code Reviewer

## ⚡ Запуск за 5 минут

### 1. Настройка окружения

```bash
# Клонируйте или скопируйте проект
cd ai-code-reviewer

# Создайте файл конфигурации
cp .env .env
```

### 2. Заполните .env файл

```env
# Обязательные параметры
ANTHROPIC_API_KEY=sk-ant-your_key_here
GITLAB_TOKEN=glpat-your_token_here

# Опциональные (можно оставить как есть)
POSTGRES_DB=codereview
POSTGRES_USER=postgres
POSTGRES_PASSWORD=secret
DATABASE_URL=postgresql+asyncpg://postgres:secret@db:5432/codereview
GITLAB_URL=https://gitlab.com
REPOS_BASE_PATH=/repos
```

### 3. Запуск

```bash
docker-compose up --build
```

### 4. Использование

1. **Веб-интерфейс**: http://localhost:8000
2. **API**: http://localhost:8000/api/health
3. **Создать анализ**: http://localhost:8000/runs/new

## 🎯 Первый анализ

### Архитектурный анализ

1. Перейдите на http://localhost:8000/runs/new
2. Заполните:
   - **Репозиторий**: `gitlab-org/gitlab-foss`
   - **Локальный путь**: `/repos/gitlab-foss`
   - **Тип**: Архитектурный анализ
3. Нажмите "Запустить анализ"
4. Ждите результат (~2-5 минут)

### Code Review MR

1. Заполните:
   - **Репозиторий**: `your-org/your-project`
   - **Локальный путь**: `/repos/your-project`
   - **Ветка**: `feature/new-feature`
   - **Тип**: MR Review
   - **MR IID**: `42`
2. Запустите анализ

## 📋 Что получите

### Архитектурный анализ
- 🏗️ Общая архитектура проекта
- 🛠️ Технологический стек
- 📁 Структура проекта
- ⚠️ Выявленные проблемы
- 💡 Рекомендации по улучшению
- 📊 Оценка сложности
- 📝 Анализ с учетом кастомных правил из MD файлов

### Code Review
- 📋 Summary изменений
- 🔒 Проблемы безопасности
- ⚡ Проблемы производительности
- 🎨 Нарушения стиля
- 🐛 Потенциальные баги
- 💡 Конкретные предложения
- 🎯 Итоговая оценка

## 🔧 API Примеры

### Создать анализ

```bash
curl -X POST http://localhost:8000/api/runs \
  -H "Content-Type: application/json" \
  -d '{
    "mode": "architecture",
    "repo_name": "myorg/myproject",
    "local_path": "/repos/myproject",
    "branch": "main"
  }'
```

### Проверить статус

```bash
curl http://localhost:8000/api/runs/1
```

## 🚨 Troubleshooting

### Не запускается?
```bash
# Проверьте логи
docker-compose logs -f

# Проверьте статус
docker-compose ps
```

### Ошибка клонирования?
- Проверьте GitLab токен
- Убедитесь в доступе к репозиторию

### Ошибка Claude API?
- Проверьте API ключ
- Убедитесь в наличии кредитов

## 📚 Дополнительная документация

- [README.md](README.md) - Полное описание
- [DEPLOYMENT.md](DEPLOYMENT.md) - Детальное развертывание
- [API_EXAMPLES.md](API_EXAMPLES.md) - Примеры API

## 🎨 Кастомизация

### Добавление собственных правил

1. **Системные правила** - редактируйте файлы в `backend/prompts/`:
   - `custom_rules.md` - правила для всех типов анализа
   - `architecture-review-prompt.md` - специфичные для архитектурного анализа

2. **Правила репозитория** - создайте папку `prompts/` в анализируемом репо с MD файлами

### Пример кастомного правила

```markdown
# Мои правила кодирования

## Обязательные проверки
- Все публичные методы должны иметь Javadoc
- Использовать только Spring Boot 3.x
- Запрещены статические методы в сервисах
```

## 🎉 Готово!

Ваш AI Code Reviewer готов к работе! 

Создавайте анализы через веб-интерфейс или API и получайте детальные отчеты от Claude AI с учетом ваших кастомных правил.