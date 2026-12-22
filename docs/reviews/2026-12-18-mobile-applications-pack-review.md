# Independent Expert Review: `synlynk/packs/mobile_applications.json` (v1.0.0)

- **Date:** 2026-12-18
- **Tracking:** `gh:#5339` / `story-1090a7c4`
- **Artifacts Reviewed:**
  - `synlynk/packs/mobile_applications.json` (`schema_version: "2.0"`, `version: "1.0.0"`, 3,210 bytes, `estimate_pack_tokens`: 618 tokens, canonical SHA-256 `7cc2ae822d8d927ca7e772e9b2a6b659c67a76b8423aab5cdaa271dbf6dcf170`)
  - `synlynk/packs/reviews/mobile_applications.json` (`schema_version: 1`, `status: "pending_owner_signoff"`, `owner_signoff: null`, matching `source_revision_sha256`)
  - `synlynk/domain_pack_schema.py`, `synlynk/domaingraph.py`, `synlynk/pack.py`, `synlynk/domain_pack_loader.py`
  - `docs/superpowers/specs/2026-12-16-continuous-eval-framework-design.md` (read from `HEAD` `f9b2ed6e`, blob `ee93fbbe`, excluded from working-tree checkout by sparse-checkout), `project-docs/decisions/2026-12-16-should-the-continuous-eval-framework-doc.md`, and `project-docs/decisions/2026-12-17-should-the-domain-pack-creator-and-updat.md`
- **Context Gap Note:** `project-docs/decisions/2026-12-18-what-eval-should-gate-whether-a-domain-p.md` is not present in `HEAD` (`f9b2ed6e`) even though `project-docs/` is included in sparse-checkout. Eval-gating alignment in Section 3 therefore follows the Phase 1 continuous-eval principles in `docs/superpowers/specs/2026-12-16-continuous-eval-framework-design.md` and the 2026-12-16/2026-12-17 DECIDE records (human-owned thresholds/gold keys, evaluator independence, and evidence-backed gating).

---

## Executive Summary

**Verdict: `insufficient`.** **Recommendation: Do NOT sign off `synlynk/packs/reviews/mobile_applications.json` (`1.0.0`) as-is.**

At 82 lines (618 estimated tokens), `synlynk/packs/mobile_applications.json` contains **two competencies, three rules, and three anti-patterns total** across both Android/Kotlin and iOS/Swift. It does not come close to giving a synlynk workspace expert-level mobile domain knowhow. Worse, it ships with **active cross-stack and runtime-indexing defects** when compiled by `synlynk/domaingraph.py` and injected by `synlynk/pack.py`:

1. `ui_layout_implementation` requires both `android_kotlin` and `ios_swift`, lists `xcodebuild`, and then sets `"verification_command": "./gradlew test"` — giving iOS UI work a Gradle command.
2. Both test tasks (`instrumented_acceptance_test` and `unit_test_verification`) require only `android_kotlin`, leaving `ios_swift` with **zero** unit-test or UI-test tasks.
3. Stack `ecosystem` values (`"jvm"` and `"apple"`) fail to match `_code_extensions()` in `synlynk/domaingraph.py` (which checks for `"kotlin"` and `"swift"`), so `.kt`, `.kts`, and `.swift` files are never indexed in `code_to_domain_index`.
4. `ios_swift.manifest_patterns` uses `"*.xcodeproj"`, which is a directory bundle on macOS; `_workspace_files()` in `synlynk/domaingraph.py` yields files only, so Xcode-project-only iOS repos fail stack detection unless `Package.swift` or `Podfile` is also present.

---

## 1. PRE-GATE

### 1.1 Line-by-Line Accuracy, Currency, and Authority Audit

Every stack attribute, rule, anti-pattern, tool, and verification command in `synlynk/packs/mobile_applications.json` is audited below.

| Pack Element | Exact Text / Value | Accurate & Current? | Authoritative Source to Cite | Assessment & Specific Caveats |
|---|---|---|---|---|
| `android_kotlin.ecosystem` | `"jvm"` | **Inaccurate for synlynk runtime** | Kotlin / Android Gradle Plugin docs (*Kotlin for Android*) | Technically Kotlin targets JVM bytecode on Android, but `synlynk/domaingraph.py` (`_code_extensions`, lines 61–77) keys off `"kotlin"` to map `{".kt", ".kts"}`. `"jvm"` yields `set()`, indexing zero Kotlin files. |
| `android_kotlin.manifest_patterns` | `["build.gradle.kts", "settings.gradle.kts", "libs.versions.toml"]` | **Accurate & current, incomplete** | Gradle User Manual (*Kotlin DSL*, *Sharing dependency versions between projects*) | Matches modern Kotlin-DSL + Version Catalog builds (basename matching in `_matches` catches `gradle/libs.versions.toml`), but misses `AndroidManifest.xml`, `gradle.properties`, `gradle-wrapper.properties`, and legacy Groovy `build.gradle` / `settings.gradle`. |
| `compose_state_hoisting` rule 1 | `"Hoist state to the lowest shared owner."` | **Accurate & current (underspecified)** | Android Developers — *Where to hoist state* (`developer.android.com/develop/ui/compose/state-hoisting`) | Correct core rule, but lacks the critical distinction between UI element state (`remember` / plain state holder) and screen/business state (`ViewModel` + `StateFlow` / `SavedStateHandle`). |
| `compose_state_hoisting` rule 2 | `"Pass stable state and event callbacks across composable boundaries."` | **Accurate & current (underspecified)** | Android Developers — *Stability in Compose* & *Thinking in Compose* | Correct UDF boundary guidance, though it does not define Compose stability (`@Immutable`/`@Stable`, immutable collections, strong skipping) or `onX` lambda conventions. |
| `compose_state_hoisting` anti-pattern 1 | `"Passing mutable state holders through unrelated navigation layers."` | **Accurate & current (vague)** | Android Developers — *Navigate with Compose* & *State holders and UI State* | Valid warning against leaking `ViewModel` or `MutableState` across unrelated nav destinations; should explicitly advise passing primitive/type-safe route IDs instead. |
| `compose_state_hoisting` anti-pattern 2 | `"Blocking the main dispatcher with synchronous work."` | **Accurate & current, misplaced** | Android Developers — *Kotlin coroutines on Android (Main-safety)* | True rule for Android main-safety/ANR prevention, but **belongs to a concurrency competency, not `compose_state_hoisting`**. Also omits `Dispatchers.IO`/`Default` and `StrictMode`. |
| `android_kotlin.tools` | `["gradle", "adb"]` | **Accurate & current (caveated)** | Gradle User Manual (*The Gradle Wrapper*); Android Developers (*Android Debug Bridge*) | Accurate tools, though tasks should prefer the repo-pinned `./gradlew` wrapper over global `gradle` to avoid toolchain drift. |
| `ios_swift.ecosystem` | `"apple"` | **Inaccurate for synlynk runtime** | Swift.org (*Swift Language*); Apple Developer Documentation | `synlynk/domaingraph.py` (`_code_extensions`, lines 61–77) keys off `"swift"` to map `{".swift"}`. `"apple"` returns `set()`, so zero Swift source files are indexed. |
| `ios_swift.manifest_patterns` | `["Package.swift", "Podfile", "*.xcodeproj"]` | **Partially broken / aging** | Swift.org (*Package Manager*); Apple Xcode Project Format; CocoaPods Docs | `Package.swift` is current; `Podfile` reflects legacy/maintenance-mode CocoaPods; **`*.xcodeproj` is broken in `domaingraph.py`** because `.xcodeproj` is a directory bundle and `_workspace_files()` yields files only. Needs `project.pbxproj`, `contents.xcworkspacedata`, and `Package.resolved`. |
| `swiftui_data_flow` rule 1 | `"Use the narrowest observable state scope that owns the behavior."` | **Accurate & current (underspecified)** | Apple Developer Docs — *Managing model data in your app* (`Observation` / `@Observable`) | Sound principle, but omits the decisive split between iOS 17+ `@Observable` (`@State` + `@Bindable` + `@Environment`) and legacy `ObservableObject` (`@StateObject` / `@ObservedObject`), as well as `@MainActor` isolation. |
| `swiftui_data_flow` anti-pattern 1 | `"Creating duplicate observable sources for the same screen state."` | **Accurate & current (underspecified)** | Apple Developer Docs — *Managing user interface state* | Correctly warns against split sources of truth, but misses the classic bug of instantiating an `ObservableObject` via `@ObservedObject` (or non-`@State` `@Observable`) inside `body`, which resets state on parent re-evaluation. |
| `ios_swift.tools` | `["xcodebuild", "xcrun"]` | **Accurate & current** | Apple `xcodebuild(1)` & `xcrun(1)` man pages; *Simctl* docs | Accurate CLI pair for building, testing (`xcodebuild test`), archiving, and managing iOS Simulators (`xcrun simctl`). |
| Task `ui_layout_implementation` | `required_stacks: ["android_kotlin", "ios_swift"]`, `tools: ["gradle", "xcodebuild"]`, `verification_command: "./gradlew test"` | **Broken / Inaccurate for iOS** | Gradle User Manual; Apple `xcodebuild(1)` | Forces iOS UI implementation through `./gradlew test`. Never invokes `xcodebuild test`. Even for Android alone, `./gradlew test` does not verify Compose UI/screenshot rendering or Android Lint. |
| Task `instrumented_acceptance_test` | `required_stacks: ["android_kotlin"]`, `tools: ["adb", "gradle"]`, `verification_command: "./gradlew connectedAndroidTest"` | **Accurate for Android (caveated); missing iOS** | Android Developers — *Test from the command line* & *Gradle Managed Devices* | Standard AGP instrumentation command, though it assumes a pre-attached `adb` device/emulator rather than Gradle Managed Devices (`allDevicesCheck`) and omits iOS `XCUITest` (`xcodebuild test`). |
| Task `unit_test_verification` | `required_stacks: ["android_kotlin"]`, `tools: ["gradle"]`, `verification_command: "./gradlew test"` | **Partially accurate for Android; missing iOS** | Android Developers — *Build local unit tests*; Apple *Testing with Xcode* | `./gradlew test` runs all build variants instead of focused `./gradlew testDebugUnitTest` (slow in multi-flavor apps). Completely lacks iOS unit testing (`xcodebuild test` / `swift test`). |

### 1.2 Uncovered Critical Topics

The pack leaves **14 essential mobile engineering domains** completely uncovered:

1. **Architecture Patterns (UDF, State Ownership & Modularization):** No guidance on unidirectional data flow (events up, immutable state down), `ViewModel` / `@Observable` model boundaries, domain/data/feature module layering, or avoiding business logic inside `@Composable` / `View.body`.
2. **Dependency Injection:** No rules on compile-time DI vs runtime graphs (`Hilt`, `Koin`, manual constructor DI on Android; initializer injection, Swift `@Environment`, `swift-dependencies`, or `Factory` on iOS) or scoping singletons vs feature-scoped dependencies.
3. **Navigation:** No coverage of Navigation Compose type-safe `@Serializable` routes / Navigation 3, back-stack state restoration, deep links / App Links on Android; nor `NavigationStack`, `NavigationPath`, coordinator routing, or Universal Links on iOS.
4. **Concurrency & Lifecycle Safety:** Missing `kotlinx.coroutines` structured concurrency, `viewModelScope`, `StateFlow`/`SharedFlow`, `collectAsStateWithLifecycle`, dispatcher injection, and `CancellationException` handling; missing Swift structured concurrency (`async`/`await`), `@MainActor`, `Sendable`, Swift 6 data-race checking, actors, and SwiftUI `.task` lifecycle cancellation.
5. **Offline & Persistence:** No guidance on Room (exported schemas, tested `Migration`s, never `fallbackToDestructiveMigration()` in prod), Proto/Preferences DataStore, or SQLDelight on Android; nor SwiftData, Core Data, SQLite/GRDB, `UserDefaults` boundaries, Keychain Services, App Groups, or offline-first sync/conflict resolution on iOS.
6. **Networking:** No coverage of Ktor / Retrofit + OkHttp (`kotlinx.serialization`, timeouts, retry/backoff, idempotency, auth token refresh interceptors) or `URLSession` (`Codable`, ATS compliance, background transfers, `ETag`/cache headers).
7. **Testing Pyramid:** No strategy separating fast unit tests (`kotlinx-coroutines-test`, Turbine, Swift Testing `@Test` / `XCTest` with fakes/protocol stubs), snapshot/UI tests (Compose UI tests, Paparazzi/Roborazzi, Robolectric, `XCUITest`, `SnapshotTesting`), and end-to-end integration gates; no guidance against `Thread.sleep` / `Task.sleep` flakiness.
8. **Accessibility:** No rules for TalkBack (`semantics`, `contentDescription`, traversal order), 48dp minimum touch targets, `sp` font scaling, or VoiceOver (`accessibilityLabel`, `accessibilityTraits`, Dynamic Type, 44x44pt tap targets, Reduce Motion, WCAG contrast).
9. **Performance:** No rules on Compose stability (`@Immutable`/`@Stable`, `derivedStateOf`, `LazyColumn` stable `key`s, Baseline Profiles, Macrobenchmark, R8 shrinking, StrictMode, ANR thresholds) or SwiftUI view identity, `@Observable` fine-grained tracking, Instruments (Time Profiler / Allocations), cold-launch budgets, and `MetricKit`.
10. **Security (OWASP MASVS):** Zero coverage of MASVS-STORAGE (Android Keystore vs iOS Keychain `kSecAttrAccessible*`, excluding caches from cloud backup), MASVS-CRYPTO, MASVS-AUTH (BiometricPrompt `CryptoObject` / `LAContext`), MASVS-NETWORK (TLS/ATS, certificate pinning trade-offs), MASVS-PLATFORM (Intent/URL scheme/WebView hardening), MASVS-CODE (no secrets in `BuildConfig` or `Info.plist`), or MASVS-RESILIENCE (Play Integrity / App Attest).
11. **CI Pipelines:** Missing Gradle build/configuration cache, KSP over `kapt`, Android Lint / Detekt / ktlint, SwiftLint / SwiftFormat, `xcodebuild` `-derivedDataPath` and SPM caching, macOS runner sizing, and headless simulator/emulator provisioning (`xcrun simctl`, Gradle Managed Devices).
12. **Code Signing & Release Distribution:** Zero guidance on `.aab` packaging, Play App Signing, keystore custody, `versionCode`/`versionName`, staged rollouts, Apple Distribution certificates, provisioning profiles, `xcodebuild -archivePath` / `-exportArchive` + `ExportOptions.plist`, `PrivacyInfo.xcprivacy` required-reason APIs, TestFlight, or App Store Connect review gates.
13. **Crash Reporting & Analytics:** No rules on Firebase Crashlytics / Sentry, uploading R8 `mapping.txt` + native symbols and Apple `.dSYM` bundles, Play Console ANR/tombstone triage, `MetricKit` `MXCrashDiagnostic`, `OSLog` `Logger` privacy redaction, or consent/ATT gating.
14. **Deprecations:** No anti-patterns guarding against deprecated APIs/toolchains: Android `AsyncTask`, `LiveData` in new Compose screens, `SharedPreferences` on main thread, Groovy Gradle builds without Version Catalogs, `kapt` (superseded by KSP), `onBackPressed()`, and `security-crypto`; iOS `ObservableObject`/`@StateObject`/`@ObservedObject` for iOS 17+ targets (superseded by `@Observable`), `NavigationView`, `PreviewProvider` (superseded by `#Preview`), CocoaPods maintenance shift (prefer SPM), and legacy `UIApplicationDelegate`-only lifecycle hooks without `UIScene`.

---

## 2. STRATEGIC KNOWHOW RUBRIC

Scoring scale: **0 = Absent / Broken**, **1 = Minimal / Stub**, **2 = Partial / Practitioner**, **3 = Expert / Production-grade**.

| Dimension | Score (0–3) | Pack Evidence | One-Line Rationale |
|---|---:|---|---|
| **Architecture guidance** | **1** | Only `compose_state_hoisting` (2 rules) and `swiftui_data_flow` (1 rule) exist; zero mention of UDF contracts, `ViewModel`/model layers, DI, navigation, or modularization. | Covers a single UI-state-hoisting fragment and omits every architectural boundary below the screen layer. |
| **Tool choice and trade-offs** | **0** | `tools` arrays contain only bare names (`["gradle", "adb"]`, `["xcodebuild", "xcrun"]`) with zero descriptions, wrapper guidance, or trade-off comparisons. | Names four CLI binaries without explaining when, why, or with what trade-offs any mobile tool should be chosen. |
| **Workflow completeness** | **1** | Defines 1 function (`client_engineering`), 1 workflow (`feature_screen_delivery`), and 3 tasks; no tasks for API/persistence integration, security/accessibility review, CI, signing, or release. | Models only a single happy-path screen slice and omits iOS verification as well as pre-code design and post-build release stages. |
| **Best-practice and anti-pattern coverage** | **1** | 3 rules and 3 anti-patterns total; `"Blocking the main dispatcher with synchronous work."` is misfiled under `compose_state_hoisting`; 14 core topics uncovered. | Provides less than a tenth of the baseline rules needed for safe mobile delivery and misclassifies concurrency under Compose state hoisting. |
| **Verification realism** | **0** | `ui_layout_implementation` binds `["android_kotlin", "ios_swift"]` to `"verification_command": "./gradlew test"`; no `xcodebuild test`, lint, screenshot, or R8 checks exist. | Assigns a Gradle command to iOS tasks, ignores `xcodebuild` in every `verification_command`, and relies on bare `./gradlew test` without lint or UI checks. |
| **Cross-stack coherence** | **0** | `ui_layout_implementation` forces both stacks onto one Gradle command; both test tasks exclude `ios_swift`; `"jvm"`/`"apple"` break `domaingraph.py` extension indexing; `"*.xcodeproj"` fails file-only globbing. | Treats `ios_swift` as an unverified afterthought and breaks `domaingraph.py` indexing for both Kotlin and Swift sources. |
| **Total** | **3 / 18** | — | **Mean score: 0.50 / 3.00 — structurally and technically far below expert level.** |

### Explicit Verification-Gate Answers

- **Is `./gradlew test` plus `xcodebuild` a credible acceptance gate?** **No.** First, `xcodebuild` is never actually invoked in any `verification_command` in the pack (it sits unused in `tools` arrays). Second, even if paired, `./gradlew test` alone only runs JVM unit tests—missing Android Lint, Detekt, Compose UI/screenshot tests, R8 shrinking/proguard validation, and instrumented/managed-device checks—while bare `xcodebuild` without `test -scheme ... -destination ...` does not define a runnable or deterministic simulator test gate.
- **Are iOS tasks wrongly given a Gradle command?** **Yes.** Task `ui_layout_implementation` declares `"required_stacks": ["android_kotlin", "ios_swift"]` and `"tools": ["gradle", "xcodebuild"]`, yet sets `"verification_command": "./gradlew test"`. Any iOS-only or dual-platform invocation of that task receives a Gradle verification command that fails on iOS workspaces and silently leaves Swift code unverified.

---

## 3. DRAFT Frozen Decision-Quality Bank (12 Trade-Off Items)

> **STATUS: DRAFT — Gold key must be owned and ratified by the human owner.**
> Per evaluator-independence and human-owned threshold rules (`docs/superpowers/specs/2026-12-16-continuous-eval-framework-design.md` §7 and `dec-74b3fb31`), this bank is a proposed draft for owner review and ratification, not a self-issued gold key.

### 3.1 Android / Kotlin (`android_kotlin`) — 6 Items

#### `AK-01`: Screen State Ownership, Process Death, and Flow Collection
- **Trade-off Prompt:** A paginated catalog screen has search query text, active filter chips, a `LazyListState` scroll position, and a live network-backed item stream. Decide where each piece of state should live and how Compose should collect the stream.
- **Acceptable-Answer Set:**
  - Keep screen/business state (`StateFlow<UiState>`) in a `ViewModel`, backing user-entered query/filter parameters in `SavedStateHandle` so they survive system-initiated process death.
  - Keep pure UI-element state (`LazyListState`, transient dialog flags) inside the composition (`rememberLazyListState` / `rememberSaveable` or a plain UI state holder), never in `ViewModel`.
  - Collect `StateFlow` in Compose with `collectAsStateWithLifecycle()` (`lifecycle-runtime-compose`) so upstream flows pause at `ON_STOP`.
- **Known Traps:**
  - Using `collectAsState()` on hot/location/network-backed flows (keeps collection active when backgrounded).
  - Storing `LazyListState` or `TextFieldState` inside a `ViewModel` (leaks UI/composition scope).
  - Putting large item lists into `rememberSaveable` / `SavedStateHandle` (`TransactionTooLargeException`).
  - Choosing `LiveData` for new Compose-first screens.

#### `AK-02`: Compose Recomposition Stability Across Module Boundaries
- **Trade-off Prompt:** A `LazyColumn` renders 500 `OrderRow` items using an `Order` data class from a pure-Kotlin `:core:model` Gradle module (which does not apply the Compose compiler plugin and holds `val items: List<LineItem>`), plus a header showing the filtered total price. Recomposition profiling shows frequent unnecessary row and header work. What changes do you make?
- **Acceptable-Answer Set:**
  - Provide stable `key`s (`items(orders, key = { it.id })`) in `LazyColumn` so insertions/reorders preserve item state and skip unchanged rows.
  - Wrap rapidly changing price/scroll aggregations in `derivedStateOf` inside `remember` so the header only recomposes when the computed total actually changes.
  - Address cross-module stability cleanly: configure a Compose compiler stability configuration file for `:core:model` / use `kotlinx.collections.immutable.ImmutableList` / map to a UI model in the Compose module, and verify with Compose compiler metrics/reports rather than guessing.
- **Known Traps:**
  - Annotating mutable classes with `@Immutable` or `@Stable` (lies to the Compose compiler and causes missed UI updates).
  - Relying blindly on strong skipping mode without stable `LazyColumn` keys or without fixing O(N) calculations running directly in `body`.
  - Calling `.sortedBy` / `.filter` inline inside `LazyColumn` `items(...)` on every recomposition.

#### `AK-03`: Navigation Payload Design Across Multi-Step Flows
- **Trade-off Prompt:** A 3-step checkout flow needs to share selected address, promo code, and payment state across screens and survive Android process death while the user switches to a banking app for 2FA. How should navigation and state sharing be structured?
- **Acceptable-Answer Set:**
  - Pass only lightweight, type-safe identifiers (e.g., `checkoutSessionId` via Navigation Compose `@Serializable` routes), never mutable state holders or large domain models.
  - Persist draft checkout data in Room/DataStore (or graph-scoped `ViewModel` + `SavedStateHandle` for small primitives) keyed by the route ID, so returning after process death rehydrates the flow.
- **Known Traps:**
  - Passing a `ViewModel` or `MutableState` directly into navigation destination lambdas.
  - Serializing an entire `Cart` graph into a `@Parcelize` nav argument (risks `TransactionTooLargeException` and split-brain copies between steps).
  - Keeping checkout draft only in an in-memory singleton DI object (lost on OS process kill during 2FA).

#### `AK-04`: Local Persistence, Schema Migrations, and Secret Storage
- **Trade-off Prompt:** An app stores structured offline records, user boolean preferences, and OAuth refresh tokens. Specify the storage technology, migration policy, and cryptographic boundary for each.
- **Acceptable-Answer Set:**
  - Structured offline records: Room (or SQLDelight) with `ksp` exported schemas, explicit `Migration(from, to)` classes tested with `MigrationTestHelper` (never `fallbackToDestructiveMigration()` in production), and `Flow` queries.
  - User preferences: Proto or Preferences DataStore (asynchronous, main-safe), avoiding `SharedPreferences` reads/writes on the UI thread.
  - OAuth refresh tokens / encryption keys: Android Keystore-backed wrapping key (`KeyGenParameterSpec` / Tink AEAD + DataStore), not `BuildConfig` or plaintext `SharedPreferences`; note `androidx.security:security-crypto` deprecation status.
- **Known Traps:**
  - Enabling `fallbackToDestructiveMigration()` in release builds (wipes user offline data on upgrade).
  - Putting structured relational queries in DataStore or `SharedPreferences`.
  - Allowing `.allowMainThreadQueries()` in Room or embedding API secrets in `BuildConfig` / `res/values`.

#### `AK-05`: Structured Concurrency, Debounced Search, and Deterministic Tests
- **Trade-off Prompt:** A type-ahead search repository debounces keystrokes, cancels superseded HTTP calls, handles errors gracefully, and must pass fast CI unit tests without wall-clock flakiness.
- **Acceptable-Answer Set:**
  - Drive search via `StateFlow` + `debounce(...)` + `flatMapLatest { ... }` inside `viewModelScope`, injecting `CoroutineDispatcher`s rather than hardcoding `Dispatchers.IO`.
  - Catch only expected domain/IO exceptions—never swallow `CancellationException` inside a broad `catch (e: Exception)` block without rethrowing it.
  - Test with `kotlinx-coroutines-test` (`runTest`, `StandardTestDispatcher`, `advanceTimeBy`) and Turbine (`test { ... }`) for deterministic virtual-time assertions.
- **Known Traps:**
  - `catch (e: Exception)` swallowing `CancellationException` (breaks `flatMapLatest` cancellation and leaks superseded requests).
  - Hardcoding `Dispatchers.IO` or `GlobalScope` inside repositories/ViewModels.
  - Using `runBlocking` + `Thread.sleep` in unit tests (slow and flaky on loaded CI runners).

#### `AK-06`: Android CI Gate vs Release Packaging & Signing
- **Trade-off Prompt:** Design the split between PR verification and release verification for a Kotlin/Compose Android app using R8 shrinking and Play App Signing.
- **Acceptable-Answer Set:**
  - PR gate: `./gradlew testDebugUnitTest lintDebug` plus fast JVM screenshot tests (Paparazzi/Roborazzi) or Detekt/ktlint, using Gradle build/configuration caches and Kotlin Symbol Processing (`ksp`) instead of `kapt`.
  - Merge/Release gate: `./gradlew bundleRelease` (`.aab` with `isMinifyEnabled = true` and `isShrinkResources = true`), Gradle Managed Devices / `connectedAndroidTest`, Baseline Profile verification, and automated upload of R8 `mapping.txt` to Crashlytics/Play Console.
  - Signing: Keep upload keystore out of git (inject via CI secrets), using Play App Signing.
- **Known Traps:**
  - Running only `./gradlew test` on PRs and skipping R8 release builds until store upload (discovers missing `@Keep` / `kotlinx.serialization` / reflection proguard rules too late).
  - Keeping `kapt` when KSP equivalents exist (severe incremental build penalty).
  - Checking `.keystore` / `.jks` or `keystore.properties` credentials into git.

---

### 3.2 iOS / Swift (`ios_swift`) — 6 Items

#### `IS-01`: `@Observable` vs `ObservableObject` and Ownership Scope
- **Trade-off Prompt:** Targeting iOS 17+, a list screen renders 200 rows; each row displays `item.title`, while a background sync frequently mutates `item.syncStatus` on a model shared across rows. Choose the observation mechanism and ownership wrappers.
- **Acceptable-Answer Set:**
  - Use the `Observation` framework (`@Observable`) so SwiftUI tracks property-level reads and skips re-evaluating row bodies that do not read `syncStatus`.
  - Own view-scoped `@Observable` models with `@State` (initialized once by SwiftUI) and pass down via plain properties, `@Bindable` (for two-way bindings), or `@Environment`.
- **Known Traps:**
  - Using `ObservableObject` + `@Published` on iOS 17+ for fine-grained models (any `@Published` change invalidates every observing view regardless of which property it reads).
  - Initializing an `ObservableObject` inside a parent view using `@ObservedObject` instead of `@StateObject` (re-allocates the model on every parent re-render, wiping state).
  - Duplicating `@Observable` properties into separate `@State` mirrors (split source of truth).

#### `IS-02`: Swift 6 Strict Concurrency and `@MainActor` Isolation
- **Trade-off Prompt:** A SwiftUI screen fetches JSON from an API, parses a 2 MB payload, and updates observable UI state under Swift 6 strict concurrency mode without hitching the main thread.
- **Acceptable-Answer Set:**
  - Isolate the UI-facing model/ViewModel with `@MainActor`, perform `URLSession.shared.data(for:)` and `JSONDecoder` parsing off the main actor (in a `nonisolated` async function or dedicated actor), and ensure transferred DTOs/models conform to `Sendable`.
  - Launch screen-bound async work via SwiftUI's `.task` modifier (or cancel stored `Task` handles on disappearance) so navigating away cancels in-flight work.
- **Known Traps:**
  - Slapping `@unchecked Sendable` on mutable classes to quiet Swift 6 warnings (reintroduces data races).
  - Running 2 MB `JSONDecoder` work inside a `@MainActor` function (blocks frame rendering).
  - Firing `Task.detached` without cooperative cancellation (`Task.checkCancellation()` / `.task`).

#### `IS-03`: `NavigationStack` Routing, Deep Linking, and State Restoration
- **Trade-off Prompt:** An app must support pushing multi-level detail screens, resetting to root, and opening a universal link directly to `Settings -> Security -> Devices` without view coupling.
- **Acceptable-Answer Set:**
  - Use `NavigationStack(path: $router.path)` driven by a `@MainActor` router holding a `NavigationPath` or typed `[AppRoute]` (`Hashable`, `Codable` enum) paired with `.navigationDestination(for: AppRoute.self)`.
  - Parse universal links into an ordered `[AppRoute]` array (`[.settings, .security, .devices]`) to reconstruct the full back-stack deterministically, and keep routes lightweight value types (IDs/enums, not ViewModels).
- **Known Traps:**
  - Using deprecated `NavigationView` or cascading `NavigationLink(isActive:)` booleans inside child views.
  - Nesting a second `NavigationStack` inside a pushed destination.
  - Storing reference-type controllers or closures inside `NavigationPath` (breaks `Codable` state restoration and creates retain cycles).

#### `IS-04`: iOS Persistence, Keychain Protection, and Network Transport Security
- **Trade-off Prompt:** An iOS app persists offline user documents, stores OAuth tokens used during background silent pushes, and talks to a regional HTTPS backend. Specify storage locations, Keychain accessibility attributes, and transport rules.
- **Acceptable-Answer Set:**
  - OAuth tokens: Keychain Services (`SecItemAdd`/`SecItemCopyMatching`) with `kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly` (since background refresh requires access after first unlock, while avoiding iCloud keychain migration if device-bound).
  - Offline documents: SwiftData / Core Data / SQLite (marked `isExcludedFromBackup` if purely regenerable cache; otherwise File Protection `completeUntilFirstUserAuthentication` / `complete`).
  - Networking: `URLSession` with strict ATS (HTTPS TLS 1.2+/1.3, no global `NSAllowsArbitraryLoads`); keep `UserDefaults` strictly for non-sensitive UI preferences.
- **Known Traps:**
  - Storing OAuth tokens or PII in `UserDefaults` or unencrypted plist files.
  - Using deprecated `kSecAttrAccessibleAlways` or setting `NSAllowsArbitraryLoads = true` in `Info.plist`.
  - Checking API keys/secrets into `.xcconfig` or `Info.plist` in source control.

#### `IS-05`: Deterministic Testing with Swift Testing, `XCTest`, and `xcodebuild`
- **Trade-off Prompt:** A team wants fast unit test feedback for view models and networking logic, plus reliable UI regression tests on headless CI runners. Choose the frameworks, test-double strategy, and CLI invocation.
- **Acceptable-Answer Set:**
  - Use **Swift Testing** (`import Testing`, `@Test`, `#expect`, parameterized `@Test(arguments:)`) for unit/domain/ViewModel logic, injecting protocol-based services or `URLProtocol` mocks instead of hitting live servers.
  - Keep **XCUITest** (`XCUIApplication`, accessibility identifiers) for end-to-end UI flows and `XCTest` `XCTMetric` for performance baselines.
  - Run headless CI with explicit scheme and simulator destination: `xcodebuild test -scheme <Scheme> -destination 'platform=iOS Simulator,name=iPhone 16,OS=latest'` (or `swift test` for pure SPM packages), using `confirmation` / expectations instead of fixed sleeps.
- **Known Traps:**
  - Running `./gradlew test` (wrong ecosystem) or omitting `-destination` in headless `xcodebuild test` (fails or builds for wrong target).
  - Waiting on async state with `Task.sleep(for: .seconds(1))` / `sleep()` in tests.
  - Using CocoaPods solely to pull test helpers when Swift Package Manager handles `Package.resolved` natively.

#### `IS-06`: Privacy Manifests, Code Signing, and TestFlight / App Store Gate
- **Trade-off Prompt:** Before shipping an iOS app that uses `UserDefaults`, reads file modification timestamps, and embeds two third-party analytics/crash XCFrameworks via SPM, what release and signing controls must gate distribution?
- **Acceptable-Answer Set:**
  - Author `PrivacyInfo.xcprivacy` declaring all Required Reason API categories (`NSPrivacyAccessedAPICategoryUserDefaults`, `NSPrivacyAccessedAPICategoryFileTimestamp`) and verify third-party SDKs ship their own privacy manifests.
  - Pin dependencies via `Package.resolved`; build release artifacts via `xcodebuild archive` + `xcodebuild -exportArchive -exportOptionsPlist ...` using CI-scoped App Store Connect API keys / certificates (never committed `.p12` secrets).
  - Retain and upload `.dSYM` archives for Crashlytics/MetricKit symbolication and increment `CFBundleVersion` monotonically per TestFlight upload.
- **Known Traps:**
  - Shipping without `PrivacyInfo.xcprivacy` (triggers App Store Connect ITMS rejection).
  - Treating `xcodebuild build` (Debug) as equivalent to `archive` + `exportArchive` (misses Release Swift optimizations, stripping, and provisioning profile/entitlement mismatches).
  - Committing distribution certificates or App Store Connect `.p8` keys into the repository.

---

## 4. Verdict, Prioritised Content Gaps & Sign-Off Recommendation

### 4.1 Verdict

- **Overall Verdict:** **`insufficient`**.
- **Calibration Note:** A compact starter pack can be acceptable if it is *accurate*, *works cleanly with the runtime compiler*, and *states honestly that it is a minimal starter*. `mobile_applications.json` v1.0.0 is neither expert-level nor ready as an honest starter: it scores **3 / 18** on the strategic rubric, omits **14 critical mobile domains**, misfiles concurrency under Compose state hoisting, gives iOS tasks a Gradle verification command (`./gradlew test`), omits iOS from all test verification tasks, and breaks `synlynk/domaingraph.py` file indexing on both Kotlin (`ecosystem: "jvm"`) and Swift (`ecosystem: "apple"`, `*.xcodeproj`).

### 4.2 Sign-Off Recommendation

**Do NOT sign off `synlynk/packs/reviews/mobile_applications.json` (`1.0.0`, `source_revision_sha256: 7cc2ae822d8d927ca7e772e9b2a6b659c67a76b8423aab5cdaa271dbf6dcf170`) as-is.** Leave `status: "pending_owner_signoff"` and `owner_signoff: null` until the P0 blockers and P1 core competencies below are addressed in a revised candidate and re-reviewed.

### 4.3 Prioritised Content Gaps to Close Before Sign-Off

#### P0 — Must-Fix Blockers (Correctness & Runtime Compatibility)
1. **Fix iOS verification mismatch:** Remove `ios_swift` from the Gradle-verified `ui_layout_implementation` task (or split into `android_ui_implementation` / `ios_ui_implementation`, or support per-stack verification), and add explicit iOS unit (`xcodebuild test` / `swift test`) and UI (`XCUITest`) tasks alongside Android's.
2. **Fix `domaingraph.py` stack indexing mismatches:** Update `ecosystem` strings so `_code_extensions()` matches `"kotlin"` and `"swift"` (e.g., `"kotlin-jvm"` / `"kotlin"` and `"swift"`), and update `ios_swift.manifest_patterns` from directory-only `"*.xcodeproj"` to file-level patterns (`"project.pbxproj"`, `"contents.xcworkspacedata"`, `"Package.resolved"`).
3. **Fix Android verification precision & competency placement:** Prefer `./gradlew testDebugUnitTest` + `./gradlew lintDebug` for fast PR verification, add Gradle Managed Devices guidance alongside `connectedAndroidTest`, and move `"Blocking the main dispatcher with synchronous work."` out of `compose_state_hoisting` into a concurrency competency.
4. **Honest scope metadata:** State the pack's maturity/scope accurately in `description` (and set `pack_type` explicitly if targeting v2.1 taxonomy parity) so workspaces do not mistake a narrow starter for full-lifecycle expertise.

#### P1 — High-Priority Core Competencies (Required for Credible Mobile Delivery)
5. **Architecture & UDF State Ownership:** `ViewModel` + `SavedStateHandle` + immutable UI state vs `@Observable` + `@MainActor` boundaries, modularization.
6. **Concurrency & Lifecycle Safety:** `kotlinx.coroutines`, `collectAsStateWithLifecycle`, dispatcher injection, `CancellationException` vs Swift structured concurrency, `@MainActor`, `Sendable`, `.task`.
7. **Navigation & Deep Linking:** Navigation Compose type-safe routes + process-death recovery vs `NavigationStack` / `NavigationPath` + Universal Links.
8. **Offline Persistence & Networking:** Room migrations + DataStore + Ktor/Retrofit vs SwiftData/Core Data + Keychain + `URLSession`, retries/timeouts/idempotency.
9. **Testing Pyramid & Determinism:** Unit (`kotlinx-coroutines-test`, Turbine, Swift Testing `@Test`), screenshot/UI (Paparazzi/Roborazzi, Compose UI, `XCUITest`), fakes/protocol stubs, zero fixed-sleep waits.
10. **Security (OWASP MASVS):** Keystore vs Keychain `kSecAttrAccessible*`, zero repo/manifest secrets, TLS/ATS, WebView/Intent/URL validation, biometrics.

#### P2 — Production Readiness & Operational Maturity (Required for Expert-Level Claims)
11. **Accessibility:** TalkBack semantics / 48dp / `sp` scaling vs VoiceOver labels/traits / 44pt / Dynamic Type.
12. **Performance:** Compose stability / `derivedStateOf` / Baseline Profiles / R8 vs `@Observable` property tracking / Instruments / MetricKit / cold start.
13. **CI, Code Signing & Release Distribution:** AAB / Play App Signing / staged rollouts / Gradle caching vs `xcodebuild archive` / `-exportArchive` / `PrivacyInfo.xcprivacy` / TestFlight.
14. **Crash, Analytics & Deprecations:** Crashlytics/Sentry symbol & mapping uploads, `OSLog` privacy redaction, ATT/consent, plus explicit deprecation rules (`AsyncTask`, `LiveData`-in-Compose, `SharedPreferences`, `kapt`, `ObservableObject` on iOS 17+, `NavigationView`, `PreviewProvider`, CocoaPods shift to SPM).
15. **Eval Gating Alignment:** Ratify an owner-controlled gold key for the Section 3 12-item trade-off bank (and update once `project-docs/decisions/2026-12-18-what-eval-should-gate-whether-a-domain-p.md` lands) before granting `mobile_applications` `"expert"` or `"recommended"` status.
