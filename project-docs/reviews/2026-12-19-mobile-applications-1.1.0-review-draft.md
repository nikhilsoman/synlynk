# Review Record Draft: `mobile_applications` 1.1.0 (G6 — Draft Stage Only)

- **Pack ID:** `software_technology/mobile_applications`
- **Version:** `1.1.0` (`schema_version: "4.0"`)
- **Status:** `pending owner` (DRAFT STAGE ONLY — gold key NOT frozen/hashed, paid eval gate NOT run, activation state NOT bumped)
- **Pack Digest (canonical SHA-256):** `87c5513530fddc2c4a2df442b529228a8b9e6b6a314396032aae064a237dfe92`
- **Author Harness:** `agy` (story `story-1fe727f0`)
- **Reviewer Harness:** `pending owner` (cross-harness review & owner sign-off required before activation)
- **Pack Artifacts:**
  - Graph pack: `synlynk/packs/mobile_applications.json` (54 nodes: 6 `stage`, 12 `source`, 36 content nodes across `concept`, `practice`, `pattern`, `anti_pattern`, `tool`, `decision`; 96 weighted edges; 6 `link_blocks`; 5 `tools`; 50-120 tokens per content node in-graph; 100% `cites` coverage)
  - Local card records: `synlynk/packs/cards/mobile_applications.json` (36 card records keyed by node ID)
  - Packaged review metadata: `synlynk/packs/reviews/mobile_applications.json` (`status: "pending_owner_signoff"`, `owner_signoff: null`)

## 14 Critical Topics Coverage (`gh:#5982`)

1. Architecture / UDF (`mobile:c-udf-architecture`, `mobile:p-compose-state-hoisting`, `mobile:p-swiftui-data-flow`, `mobile:ap-duplicate-observable-state`)
2. Dependency Injection (`mobile:d-di-graph-choice`, `mobile:p-hilt-scoping`)
3. Navigation (`mobile:pat-typed-navigation`, `mobile:ap-nav-state-leak`)
4. Concurrency (`mobile:p-coroutine-main-safety`, `mobile:ap-blocking-main-thread`, `mobile:p-swift-structured-concurrency`)
5. Persistence (`mobile:p-offline-queue`, `mobile:t-room-persistence`, `mobile:pat-swiftdata-repository`)
6. Networking (`mobile:pat-idempotent-retry`, `mobile:ap-unbounded-retry`)
7. Testing (`mobile:p-android-unit-and-compose-tests`, `mobile:p-ios-xctest-suite`, `mobile:t-xctest-runner`)
8. Accessibility (`mobile:p-mobile-accessibility`, `mobile:ap-missing-a11y-labels`)
9. Performance (`mobile:p-android-baseline-profiles`, `mobile:p-ios-instruments-profiling`)
10. Security / MASVS (`mobile:c-masvs-storage-network`, `mobile:p-platform-keystore-keychain`, `mobile:ap-hardcoded-secrets`)
11. CI (`mobile:p-ci-deterministic-builds`, `mobile:t-gradle-wrapper`)
12. Signing and Release (`mobile:d-android-aab-signing`, `mobile:p-ios-internal-testflight`, `mobile:t-xcrun-codesign`)
13. Crash / Analytics (`mobile:p-android-crash-retrace`, `mobile:p-ios-dsym-symbolication`, `mobile:t-adb-logcat`)
14. Deprecations (`mobile:ap-legacy-asynctask-observable`, `mobile:d-deprecation-migration-gate`)

## `verify_cmd` Execution Results (2026-12-19)

Host environment: macOS (`arm64-apple-macosx27.0.0`, synlynk worktree without Android SDK / Gradle wrapper / Xcode.app).

| Target | Command | Exit | Observed Output / Notes |
| --- | --- | --- | --- |
| `tool:xcrun` | `xcrun --version` | `0` | `xcrun version 72.` |
| `tool:swift` | `swift --version` | `0` | `Apple Swift version 6.4.2` |
| `tool:xcodebuild` | `xcodebuild -version` | `1` | `xcode-select: error: tool 'xcodebuild' requires Xcode, but active developer directory '/Library/Developer/CommandLineTools' is a command line tools instance` (prerequisite marked in `tools.xcodebuild.install`: requires full `Xcode.app` + `xcode-select`) |
| `tool:gradle` | `./gradlew --version` | `127` | `[Errno 2] No such file or directory: './gradlew'` / `zsh: no such file or directory: ./gradlew` (prerequisite marked in `tools.gradle.install`: requires Android Gradle project root with `./gradlew` and JDK) |
| `tool:adb` | `adb version` | `127` | `adb: command not found` outside sandbox / `PermissionError: [Errno 1] Operation not permitted` in sandbox (prerequisite marked in `tools.adb.install`: requires Android SDK Platform-Tools on `PATH`) |
| `node:mobile:p-offline-queue` | `./gradlew testDebugUnitTest` | `127` | Verified via offline fake `command_runner` in `test_mobile_applications_draft_pipeline_and_offline_fact_check` |
| `node:mobile:p-android-unit-and-compose-tests` | `./gradlew testDebugUnitTest` | `127` | Verified via offline fake `command_runner` in `test_mobile_applications_draft_pipeline_and_offline_fact_check` |
| `node:mobile:p-ios-xctest-suite` | `xcodebuild test` | `1` | Requires full Xcode.app; verified via offline fake `command_runner` |
| `node:mobile:d-android-aab-signing` | `apksigner verify --print-certs app-internal-release.aab` | `127` | `apksigner` absent in sandbox; verified via offline fake `command_runner` |
| `node:mobile:p-ios-internal-testflight` | `codesign --verify --deep --strict AppInternal.ipa` | `1` | `AppInternal.ipa: No such file or directory`; verified via offline fake `command_runner` |

## Source Digests (`pending:unfetched`)

Source `content_hash` digests are NOT yet pinned from fetched page bytes; all 12 source nodes carry `"content_hash": "pending:unfetched"` and are pending a network fetch by the owner-gated freshness check (`domain_pack_updater.py`). Activation, review-record attestation, and eval-gate readiness fail closed while any source remains `pending:`.

Pending source URLs (12):
1. `s1`: https://developer.android.com/topic/architecture
2. `s2`: https://developer.android.com/develop/ui/compose/state
3. `s3`: https://developer.android.com/training/dependency-injection/hilt-android
4. `s4`: https://developer.android.com/kotlin/coroutines/coroutines-best-practices
5. `s5`: https://developer.android.com/topic/architecture/data-layer/offline-first
6. `s6`: https://developer.android.com/topic/performance/baselineprofiles/overview
7. `s7`: https://developer.android.com/studio/publish/app-signing
8. `s8`: https://developer.apple.com/documentation/swiftui/managing-model-data-in-your-app
9. `s9`: https://docs.swift.org/swift-book/documentation/the-swift-programming-language/concurrency/
10. `s10`: https://developer.apple.com/documentation/xctest
11. `s11`: https://developer.apple.com/documentation/xcode/diagnosing-issues-using-crash-reports-and-device-logs
12. `s12`: https://mas.owasp.org/MASVS/

## Contested Gold-Key Items (`pending owner`)

No gold key was frozen or hashed in this draft stage. The following contested/threshold items are recorded for owner resolution before running the paid eval gate:

1. **DI framework threshold (`mobile:d-di-graph-choice`)**: `pending owner` — whether Hilt vs. Koin (Android) and protocol factories vs. Swinject (iOS) should be scored equally or prefer compile-time Hilt on Android.
2. **Persistence baseline (`mobile:pat-swiftdata-repository`)**: `pending owner` — whether iOS 17+ SwiftData vs. CoreData/GRDB is acceptable for apps supporting iOS 15/16.
3. **Certificate pinning (`mobile:c-masvs-storage-network`)**: `pending owner` — whether MASVS-NETWORK L2 certificate pinning is required or optional due to rotation risk.
4. **Signing artifact format (`mobile:d-android-aab-signing`)**: `pending owner` — whether enterprise sideloaded APKs count as acceptable when Play App Signing AAB is specified.
