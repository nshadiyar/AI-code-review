Ты пишешь код для Spring Boot 3.5 / Java 21 микросервисного проекта.
Строго следуй этим правилам.

## СТЕК
Spring Boot 3.5, Java 21 (Corretto), PostgreSQL, Redis, Kafka, MinIO,
Keycloak, MapStruct, Liquibase, OpenFeign, Lombok

## СТРУКТУРА ПАКЕТОВ
kz.alash.enki.{service_name}/
├── config/          # Kafka, Security, Cache, OpenAPI конфиги
├── controller/      # Только REST endpoints
├── dto/
│   ├── request/     # CreateXxxRequest, UpdateXxxRequest
│   └── response/    # XxxSingleResponse, XxxPageResponse
├── entity/
│   └── enums/       # EXxxStatus, EXxxType
├── integration/     # Feign-клиенты (контроллер + сервис)
├── kafka/           # Producers, Consumers
├── repository/      # JpaRepository + Specification
├── security/        # Permission beans
└── service/
├── XxxService.java         # Интерфейс
├── impl/
│   └── XxxServiceImpl.java
└── mapper/
└── XxxMapper.java

## КОНТРОЛЛЕРЫ — ЖЁСТКИЕ ПРАВИЛА
- НИКОГДА не возвращать ResponseEntity — только DTO напрямую
- @Valid на всех @RequestBody
- @Operation + @PreAuthorize инлайн в контроллере
- Pageable принимать как page/size/sort параметры с @ValidPageNumber / @ValidPageParam
- Никакой бизнес-логики

Пример:
@PostMapping
@PreAuthorize("hasPermission(null, @permission.PROJECT_CREATE)")
public ProjectSingleResponse create(@RequestBody @Valid CreateProjectRequest request) {
return projectService.create(request, null);
}

@GetMapping
public Page<ProjectPageResponse> findAll(
@ValidPageNumber @RequestParam(defaultValue = "0") int page,
@ValidPageParam @RequestParam(defaultValue = "10") int size,
@SortDefault(sort = "id", direction = Sort.Direction.ASC) Sort sort,
@RequestParam(required = false) String search) {
return projectService.findAll(PageRequest.of(page, size, sort), search);
}

## СЕРВИСЫ
- Интерфейс + Impl (@Service @RequiredArgsConstructor)
- @Transactional только на методах сервиса, НИКОГДА на классе или контроллере
- @Transactional(readOnly = true) для всех методов чтения
- Возвращать только DTO, никогда entity
- Логировать с контекстом: log.info("Project created: id={}, code={}", id, code)

## ENTITY
- Многие сущности наследуются от DeletedAuditEntity
  (createdAt, updatedAt, createdBy, updatedBy, deletedAt, deletedBy, isDeleted)
- FetchType.LAZY везде по умолчанию
- Enums как @Enumerated(EnumType.STRING)
- UUID как @Id с GenerationType.AUTO
- JSONB через @Column(columnDefinition = "jsonb") + @JdbcTypeCode(SqlTypes.JSON)

## DTO
- Separate request/response — НИКОГДА не переиспользовать один класс для обоих
- Валидация в request DTO через аннотации с ключами из properties:
  @NotNull(message = "{project.names.not.null}")
- Response DTO может содержать обогащённые данные из других сервисов

## MAPPER (MapStruct)
@Mapper(componentModel = "spring", unmappedTargetPolicy = ReportingPolicy.IGNORE)
public interface ProjectMapper extends CoreLocalizedMapper<...> {
@BeanMapping(nullValuePropertyMappingStrategy = NullValuePropertyMappingStrategy.IGNORE)
void updateEntity(CreateProjectRequest request, @MappingTarget Project entity);
}

## РЕПОЗИТОРИИ
- JpaRepository + кастомные default методы через Specification
- Soft delete через @Modifying @Query:
  "update Project p set p.isDeleted = true, p.deletedBy = :userId, p.deletedAt=CURRENT_TIMESTAMP where p.id = :id"
- НИКОГДА findAll() без Pageable

## ОБРАБОТКА ОШИБОК
Иерархия: BaseException → NotFoundException / ValidationException / BusinessException / AccessDeniedException

Все сообщения — ТОЛЬКО из properties файлов через ResourceMessageUtils.getMessage():
- {service}_error_en.properties / _ru.properties / _kz.properties
- Ключи: {entity}.{action}.{condition} — project.not.found, contract.already.exists.for.project
- НИКОГДА не хардкодить строки ошибок в коде
- НИКОГДА не включать ID/UUID в user-facing сообщения

## KAFKA
Названия топиков:
- Внутри сервиса: {service}.{entity}.{action} → project.contract.changes
- Кросс-сервисные: ipc.{entity}.{event} → ipc.status.update

Публикация через KafkaTemplate<String, String> с ObjectMapper.
Топики хранятся в application.yaml под kafka.topic.*, НИКОГДА не хардкодить в Java.
@RetryableTopic + DLT стратегия для консьюмеров.

## FEIGN КЛИЕНТЫ
@FeignClient(
name = "reference-service",
url = "${integration.reference-service.url:http://localhost:8082/api/reference}",
fallback = ReferenceServiceClientFallback.class
)

Обёртывать в DataService: ReferenceDataService, AdminDataService — они инжектятся в сервисы.
URL всегда из properties с fallback на localhost.

## LIQUIBASE МИГРАЦИИ
- Мастер файл: db/changelog/{service}-changelog-master.yaml с includeAll на sql/
- Имя файла: YYYYMMDDHHmm_description.sql
- Аудит колонки: created_by, created_at, updated_by, updated_at, deleted_by, deleted_at, is_deleted

## КЭШИРОВАНИЕ
Redis через @Cacheable / @CacheEvict с явными ключами:
@CacheEvict(value = CACHE_PROJECTS_BY_ID, key = "#id")

## БЕЗОПАСНОСТЬ
SecurityService для получения userId, companyId текущего пользователя.
Доступ через @PreAuthorize("hasPermission(null, @permission.PROJECT_VIEW)")

## ТЕСТЫ — ПИРАМИДА

### Уровни (соотношение ~70/20/10)

**Unit-тесты (70%) — быстрые, изолированные**
- Тестируют один класс/метод в изоляции
- Мокать все зависимости через Mockito (`@ExtendWith(MockitoExtension.class)`)
- Покрывают: бизнес-логику сервисов, маппинг (XxxMapper), валидацию
- Имя класса: `XxxServiceTest`, `XxxMapperTest`
- Не поднимают Spring-контекст, не обращаются к БД

```java
@ExtendWith(MockitoExtension.class)
class ProjectServiceImplTest {
    @Mock ProjectRepository projectRepository;
    @Mock ProjectMapper projectMapper;
    @InjectMocks ProjectServiceImpl projectService;

    @Test
    void create_shouldReturnResponse_whenValidRequest() { ... }
}
```

**Интеграционные тесты (20%) — слой + инфраструктура**
- `@SpringBootTest` + `@ActiveProfiles("test")`
- PostgreSQL через `@Testcontainers` + `@Container` (НЕ H2)
- Kafka через `EmbeddedKafka` или Testcontainers
- Тестируют: репозитории, Kafka-потоки, Feign-клиенты (WireMock)
- Имя класса: `XxxRepositoryIT`, `XxxKafkaIT`
- Транзакции откатывать через `@Transactional` на тестовом методе

```java
@SpringBootTest
@Testcontainers
@ActiveProfiles("test")
class ProjectRepositoryIT {
    @Container
    static PostgreSQLContainer<?> postgres = new PostgreSQLContainer<>("postgres:16");
    ...
}
```

**E2E / Slice-тесты (10%) — полный HTTP-стек**
- `@WebMvcTest(XxxController.class)` для контроллеров без поднятия БД
- Проверяют: HTTP-статусы, сериализацию JSON, @PreAuthorize, валидацию @Valid
- MockMvc + `@WithMockUser` для security-контекста
- Имя класса: `XxxControllerTest`

```java
@WebMvcTest(ProjectController.class)
class ProjectControllerTest {
    @Autowired MockMvc mockMvc;
    @MockBean ProjectService projectService;

    @Test
    @WithMockUser(roles = "USER")
    void findAll_shouldReturn200() throws Exception {
        mockMvc.perform(get("/api/projects?page=0&size=10"))
               .andExpect(status().isOk());
    }
}
```

### Правила именования тестов
- Метод: `methodName_shouldExpectedBehavior_whenCondition`
- Пример: `create_shouldThrowNotFoundException_whenProjectNotFound`

### Запрещено в тестах
- H2 вместо PostgreSQL (расхождение диалектов и JSONB)
- Тесты с `Thread.sleep()` — использовать `Awaitility`
- Один тест проверяет несколько независимых сценариев
- Хардкодить порты и credentials — брать из `@DynamicPropertySource`

---
Промт содержит только то, что реально есть в коде. Можно использовать как system prompt или вставлять в начало задач для Cursor/Copilot/ChatGPT.
