# General Structure Guide

This guide holds the details and rationale for `rules.md`. `rules.md` is what is read while working; this guide is the appendix a person or a model opens for one section at a time. In this document, `ARCHITECTURE.md` means the document at the repo root of a project that applies this structure (§13).

This architecture **groups code by feature, divides responsibility inside a feature, and connects work that spans multiple features explicitly**.

The goal is not to force the same classes and call order on every task. The goal is to **make the location of code, the execution path, the owner of state and resources, and the impact range of a change predictable**.

Start the structure with the fewest parts. Add a split from the §14 table only when its trigger becomes true. Keep the rules by the checks in §15.

## 1. Distinguish Feature and Layer.

A Feature is the boundary that divides functionality, such as login, running, device, and record. A Layer is the criterion for dividing responsibility inside each feature.

Feature and Layer are logical boundaries of code. By default, divide them with folders and packages inside one build module (the app module, the app target). Split into build modules (Gradle modules, SwiftPM targets) only when the build module split trigger in §14 is true.

| Layer | Responsibility | Examples |
|---|---|---|
| Presentation | Collects input and displays the screen | Screen, UI component |
| Application | Handles requests, coordinates work, manages state and session lifetime | Store, Controller, Handler |
| Domain | Business rules and judgment | Start conditions, distance calculation, record validation |
| Data | External I/O implementation | Repository implementation, server/DB/device adapter |

Distinguish the three names in Application by lifetime.

| Name | Lifetime | What it does |
|---|---|---|
| Store | Screen lifetime | Holds screen state, observes business state, and converts it to screen form. If the business state lives only inside this screen and only this screen changes it (the §14 Controller trigger is false), the Store may hold the business state directly. When the trigger becomes true, move that state to a Controller and the Store only observes |
| Controller | The retention scope of the state and resources it owns (app, login, etc.). It can outlive the screen | Owner of business state and resource use. Create and finish an individual task session object separately, with task lifetime (§7) |
| Handler | One request | Holds no state. Handles one request and ends |

Put in a Feature only the Layers that have a real responsibility. Add Presentation, Application, and Data when their responsibility appears (screen, request handling and state, external I/O). Split Domain only when the §14 trigger is true. Do not create a class that only passes calls through without judgment, conversion, or lifetime management.

Production source code has three top-level areas. Resource, test, and build-setting folders sit beside them by platform convention.

```
src/
├── app/                                  assembly and connection only (no business rules)
│   ├── di/            calls each Feature's api entry files to assemble it
│   ├── routing/       moves between screens through api screen entry points
│   ├── bridge/        A api contract ◀─implements─ Bridge ─calls─▶ B api
│   └── coordinator/   multi-Feature writes with an order or a failure policy
│
├── features/
│   └── <Feature>/
│       ├── api/
│       │   ├── contract files   public API · contracts a Bridge implements · public values
│       │   └── entry files      factories · screen entry points
│       ├── presentation/   Screen · UI components
│       ├── application/    Store · Controller · Handler · internal I/O contracts
│       ├── domain/         immutable values · pure rules
│       └── data/           internal contract implementations · Feature-only resource adapters
│
└── core/                                 shared technology (no Feature, no business rules)
    ├── types/          identifiers and unit values with no behavior
    ├── concurrency/
    ├── storage/
    ├── designsystem/
    └── <shared resource>/   clock · ble …  (the resource owner lives here)
```

`api/` holds exactly two kinds of files. Contract files hold the Feature's public API that others call (implemented inside the Feature, handed out by an entry file), the contracts App's Bridge implements, and the values the Feature makes public; they reference only the Feature's own `api/` contract files and `core/types`. A value the outside sees is defined once here, and the Feature's Domain, Application, Presentation and Data use that same value; a contract file never names a Domain type, because App would then have to name it too. Entry files hold the factories and screen entry points; they may reference every Layer of the Feature to assemble it, but their public signatures expose no Data or internal concrete type. The Feature's own Layers reference its contract files as the §4 table lists (Domain and Data only their values), never its entry files, so there is no cycle between `api/` and the Layers.

## 2. App assembles and connects the features.

App is responsible for the following.

- Connecting external implementations to Features
- App initialization and screen navigation
- Connecting and managing the app-wide authentication session
- Coordinating work that spans multiple Features

Decide where an external implementation lives by its kind and usage scope.

- Put technical implementations (HTTP client, DB connection, location, clock, device resource management used by multiple Features) in the shared area (`core`), both contract and implementation. The list of `core` areas is an example, not a closed set.
- `core/types` holds only identifiers and unit values with no behavior (a device id, a dBm value). A type with business rules stays in its Feature even if several Features would like to share it.
- A shared resource in `core` (clock, BLE, location) owns the platform resource (§9). Its public signatures expose its own value types or `core/types`, never a platform SDK type. A Feature's Application references this contract directly and receives the instance through its constructor. Do not put a Data class in between that only forwards to it.
- Put a server or device adapter that only one Feature uses in that Feature's Data. A technical implementation whose usage scope widens can move to `core`.
- Ownership of business rules and business data (for example, the running record Repository) stays with the responsible Feature, even if several features use it. Provide it to other features through a public API or a read contract.

App references Features and `core` to assemble implementations. A Feature can reference `core`, but does not reference App or other Features. `core` does not reference App or Features. Decide the instance count and sharing scope by the lifetime criteria in §7.

App is not an intermediate step that every call passes through. Handle work that ends inside one feature, such as a profile lookup or an internal running calculation, in that Feature.

## 3. The execution path passes only through the responsibilities the task needs.

Typical execution flows are as follows.

- Simple lookup: Screen → Store → Repository → external system
- Work with business judgment: Screen → Controller or Handler → Domain judgment → external I/O
- Cross-feature work: request → Coordinator → each Feature's public API

```
 Reading across Features
   A.application ─▶ [A api contract] ◀─implements─ app/bridge ─▶ B api ─▶ B internals

 Using a shared resource
   store ─▶ controller ──lease──▶ core/<resource> owner ─▶ platform API

 Feature-only resource or storage
   store ─▶ controller ─▶ [application contract] ◀─implements─ data adapter ─▶ platform API · core/storage

 Multi-Feature write
   app/coordinator ─▶ A api run ─▶ B api run ─┬─ failure: undo in reverse order
                                             └─ success: state + pending record saved atomically
                                                      ─▶ deliver ─▶ delete the pending record
                                                      (after a restart, deliver what remains)
```

Do not use a fixed order such as `Feature → App → Domain → Data`. Feature and App are areas of code, while Domain and Data are divisions of responsibility.

Within one task, decide the order of external I/O by the kind of result.

| Kind | Examples | Order |
|---|---|---|
| Follow-up work of a confirmed result | Completion sound, sync request, notifying other Features | Run after the confirmed save finishes. If the save fails, do not run it and return the failure to the caller. A failed follow-up does not undo the confirmed save. Follow-up work that must run is left as a pending record (§11) and retried. A step whose failure must cancel the whole task is not follow-up work but a step before confirmation; write it that way in the Coordinator's step table. |
| Real-time warning | Heart rate upper limit warning, disconnect vibration | Run right after the Domain judgment. Do not wait for the save |
| Resource control | Sensor start/stop, scan, background execution | Follow the lease and lifetime rules (§9). Decide it separately from the save result |
| Real-time value | Sensor sample, progress | Emit directly as state |

If a save fails, either roll back the in-memory state already changed, or change it only after the save succeeds from the start. Decide whether to keep a resource when a save fails (for example, whether to leave the sensor on for a retry) by that task's failure policy.

## 4. Distinguish execution flow from code dependency.

The path that requests data at runtime can differ from the direction the source code references.

A reference means any use of a type or symbol declared in another place, whether or not an import line names it.

| Referencing side | `core/types` | `core/concurrency` | `core/storage` | `core/designsystem` | `core` shared resources | own `api/` contract files |
|---|:-:|:-:|:-:|:-:|:-:|:-:|
| `api/` contract files | ● | | | | | ● |
| `api/` entry files | ● | ● | ● | ● | ● | ● |
| Presentation | ● | | | ● | | ● |
| Application | ● | ● | | | ● (contract) | ● |
| Domain | ● | | | | | ● (values) |
| Data | ● | ● | ● | ✕ | ● | ● (values) |
| App | ● | ● | ● | ● | ● | ● (every Feature's, entry files too) |

- Presentation uses its Application's input and state contracts, its Domain values, its `api/` contract files, the design system, and `core/types`, and nothing else. An external SDK type or a Data type reaches a screen only after Application converts it into a screen type.
- Application uses its Domain, its `api/` contract files, the I/O contracts it defines, `core/types`, `core/concurrency`, and `core` shared-resource contracts. It does not name a Data concrete type or a `core` implementation such as a file store; a Data adapter uses that.
- Domain is synchronous calculation. It does not suspend (`async`, `suspend`), call an I/O contract, or read the clock or settings; the caller passes time, settings and data in as values. Then a Domain test is input and expected output, with no fake and no waiting. If a decision needs more data partway, Domain returns what it needs as a value and Application fetches it; Application does not branch on business rules itself.
- Domain references only its own Feature's Domain, the values in its `api/` contract files, the language's standard library, the pure libraries `ARCHITECTURE.md` lists (for example, a decimal or unit-conversion library), and `core/types`. The rule is a list of what is allowed: a Layer or a library added later is forbidden until it is put on the list.
- Data implements Application's I/O contracts and accesses external systems. It uses only the values in its `api/` contract files and does not implement the contracts there. It does not reference the design system.
- `api/` entry files connect the real implementations to the contracts.

The execution path runs Application → Data, while the code dependency runs Data → Application, because Data implements Application's contract.

Place a contract by who implements it. A contract that the Feature's own Data implements lives in Application: inside the file that uses it, or, when several files use it, in one file named after the contract (not in a `ports/` or `interfaces/` folder, F8). A contract that App's Bridge implements lives in an `api/` contract file. The contract for an app-wide shared external implementation lives in `core` (§2). Create a contract (interface) only when the §14 trigger is true.

The dependency directions between areas are `App → Feature api`, `App → core`, and `Feature → core` (by folder and package, or by module if split into build modules). Features do not reference each other, `api/` included. App connects public APIs and read contracts (§5, §11).

## 5. A Feature connects to the outside through a public contract.

Express the functionality offered to the outside as a small public API.

For example, Running provides `start()`, `stop()`, a current state stream, and a fact stream of what happened. It hides the internal Controller, Repository, and session objects.

A Feature does not directly reference another Feature's internal Store or implementation objects. Code that connects multiple features uses each feature's public API.

When a Feature passes a request to App, it also uses an injected interface or callback. A Feature does not directly reference App's concrete Coordinator.

The public API lives in `api/` (§1): contract files for what other code calls or implements, entry files for assembly and screens. Code outside the Feature reaches it only through these files, and only App reaches them; another Feature never does.

An extension (Swift `extension`, Kotlin extension function, and the like) can carry a reference across a boundary without naming the boundary. So:

- Do not add members visible outside the file to a type declared in another boundary of the project. Adopting an interface or protocol is allowed.
- Members added to language or platform types (strings, UI base types) and visible outside the file live only in `core`, for example the design system's modifiers and tokens. Inside a Feature, add them with file scope only.

## 6. Each Feature assembles its own internal objects.

A Feature's assembly code, the Component or DI module in its `api/` entry files, is responsible for creating and connecting internal objects. App calls these entry points; it does not create a Feature's internal objects itself.

Taking Running as an example:

| Assembly owner | What it connects |
|---|---|
| App | Provides the location implementation, storage, and clock to Running |
| RunningComponent | Creates and connects the Repository, Controller, and API implementation |
| RunningController | Creates and ends the running session that is in progress |

When an object is added inside a Feature, edit that Feature's assembly code. If the public contract stays the same, App's connection code can stay as it is.

A Component handles assembly. Actual `start()` or `stop()` calls do not need to go through the Component.

## 7. Decide creation timing and retention scope separately.

The fact that a Coordinator uses a Feature does not mean you create all of that Feature's objects at app start.

For each object, decide the following.

- When to create it: app start, first use, user login, task start
- When to release it: screen exit, task end, logout, process exit
- Who shares the same object

You can keep a light manager or API and create the actual task session only when needed. For example, keep RunningController, and create RunningSession at `start()` and remove it at `stop()`.

An owner that must be alive at an entry point where the platform relaunches the app (for example, iOS BLE state restoration, Android process restart) is created at the app launch entry point, not at screen entry (§16).

`lazy` and providers are means of delaying creation time. They do not automatically solve the retention scope or release policy of the object.

For Controllers and shared resource owners, write the creation time, release time, and sharing scope in one line in the owner table (§13).

## 8. Callers that control the same task connect to the same owner.

The logout Coordinator must also be able to end a run that a screen started. Both callers must connect to the same running manager.

Do not create a new running manager or session in order to end. If no session is running, an end request returns without creating new work. However, if a resume intent is stored beyond process exit, release it (§16).

Decide whether to share by the lifetime of the state and resources an object manages, not by the object's name.

## 9. Give state and resources a single owner.

Do not change the same fact independently from multiple Stores.

- The running session owner changes the actual running state.
- The screen Store observes that state or converts it to a screen display form.
- The authentication session owner confirms the login state.

Distinguish business state from screen state. If background work must continue after the screen ends, do not tie that work's owner to the screen lifetime.

Shared resources such as location tracking, BLE, and a send loop follow these rules.

- Only the owner of the resource calls platform APIs (`BluetoothGatt`, `BluetoothLeScanner`, `CBCentralManager`, location APIs, etc.).
- The owner of a resource several Features use lives in `core`. The owner of a resource only one Feature uses is that Feature's Data adapter. A Feature's Controller owns the lifetime of its task and, when a lease exists, holds the lease; it does not own the resource itself.
- Users receive the owner through their constructor, not through a global instance, so a test can put a fake clock or a fake resource in its place.
- Add a lease only when the lease trigger in §14 is true. If it is false (only one path starts and stops the resource, or several paths have the same lifetime), the user calls the owner's start and stop directly, and the owner manages that lifetime.
- When a lease exists, the user receives a lease from the owner and returns it when done. The return must also happen on failure and cancellation paths.
- When a lease exists, the owner decides the resource configuration by looking at the remaining leases. When a lease return stops the resource, it stops only after the last lease is returned. So one user's release does not interrupt another user's work. There are two exceptions: loss of availability (a permission or radio power change), and preemption under the preemption policy written in §16.
- Attach the lease lifetime to the task or session, not the screen.

How the owner handles concurrent requests, cancellation, platform callbacks, and restoration is decided by the behavior contract in §16. The isolation of each part is in §20. Work that must outlive a screen or a request is created and owned by its owner (a Controller, or a Coordinator for R13 work), not by the caller; no background work runs without an owner.

## 10. A Coordinator owns the work procedure across multiple features.

State the following explicitly in a Coordinator.

- The work to request and its execution order
- The work that may run concurrently
- The completion criterion
- Failure, cancellation, and timeout handling
- What happens when undoing an earlier step fails
- Duplicate request and retry policy

Each Feature performs the actual business rules and resource cleanup. A Coordinator does not take on running calculation or the BLE connection implementation.

Create a Coordinator only for a task that spans two or more Features and has an order or a failure policy (§14). A screen that only reads two Features does not need one; a Bridge or the Feature's own Controller handles it. One task has one Coordinator. A failure before the confirmed save undoes the finished steps in reverse order, using the undo each Feature's public API offers.

For example, logout can be connected as follows.

`block new work → clean up running and devices → delete credentials → confirm logout state`

Decide this order and the behavior on failure by service policy. Do not apply a blanket rule that always blocks logout because cleanup failed, or always ignores the failure. Record the chosen policy for each Coordinator in a per-step table (step | on failure | on cancel | timeout | if the undo fails), and cover each cell of the table with a test.

Undoing an earlier step goes through the owning Feature's public API, and it can fail too. Decide that case like any other: the Coordinator reports the original failure and the undo failure together, and leaves a state from which the half-applied work can be found and repaired. Do not swallow the undo failure (`try?`, an empty `catch`), and do not let it replace the original error.

Distinguish an API that must confirm completion from one that only sends a signal. State in the contract what is complete at return time.

The Coordinator owns the task's lifetime, so nothing outside it decides when the task stops halfway.

- **Duplicate request.** Take the task key (for example, the order id) before the first suspension point. A second request with the same key joins the running task and gets its result; it does not start a second run.
- **The caller leaving.** A screen closing cancels only the screen's observation. The task keeps running until it completes or undoes. Only an explicit cancel command cancels it, and cancellation follows the policy table.
- **Process exit.** Save the progress needed to finish or undo (the steps done, the undo still owed). On relaunch, the Coordinator reads it and finishes or undoes. Background time on a mobile platform is limited (§16); work that must complete without a relaunch belongs to a server.
- **Retained by App.** App keeps the Coordinator for the task's lifetime, not the screen's (§7).

## 11. Distinguish State, Event, and Command.

| Kind | Meaning | Examples | Delivery method |
|---|---|---|---|
| State | Current state | Logged in, running | The owner emits it through the state stream of its public API. The stream gives a new subscriber the current state first, then delivers later changes. Do not sync the current state by querying and then subscribing. Inside the same Feature, observe it directly. For another Feature to see it, the consuming side defines the read contract it needs, and App connects that contract to the source owner's state stream |
| Event | A fact that happened | Session expired, workout completed | The owner emits it through the fact stream of its public API. The one that receives it in another Feature and triggers work is the Coordinator |
| Command | A request to act | Logout request, running end request | Call the receiver's public API directly |

If you need the current state, observe the state. If you need work and a completion check, request it explicitly.

A side that only shows another Feature's result (record list, statistics) does not subscribe to Events. It observes stored data or state.

App's connection code (Bridge) translates types at a Feature boundary, so it does not fall under the §1 ban on "classes that only pass calls through."

Do not create a global EventBus. Do not leave order-sensitive work to subscribers' reactions.

A fact stream reaches only those subscribed at that moment. Follow-up work that must run regardless of process exit or subscription timing is not left to stream reception alone.

- The Feature that produced the fact leaves a pending record saved atomically with the confirmed save: in the same DB transaction, or in the same file written atomically (write a temporary file, then rename it over the old one). If the store cannot save both at once, change the store structure; do not drop the pending record.
- Provide the unprocessed list and the processed mark so the handler can write them. If the handler is another Feature or a Coordinator, provide them through a public API.
- Decide the handler by task scope. Follow-up work that ends inside one Feature goes to that Feature's Application handler. Work that spans multiple Features goes to a Coordinator. Do not create a Coordinator just because a pending record exists.
- The handler activates the subscription to new-record notifications first (a public fact stream if the handler is outside the Feature, an internal notification if it is inside the same Feature), and only then queries the unprocessed list. Do not create a public fact stream for processing inside the same Feature (§14). That way there is no gap between the query and the subscription. When a dropped subscription reconnects, query the unprocessed list again. The same record can arrive both from the query and from the stream, so the receiving side's processing must give the same result when it receives the same fact twice.
- If processing fails, reprocess it even during execution, according to the retry condition and delay the handler defines. If it must be processed while no process exists, connect it to the platform's scheduled execution.
- Mark it as processed only after you confirm success. Do not leave a non-retryable failure in the unprocessed list. Confirm it as a failed state.

## 12. As scale grows, split assembly and workflow by responsibility too.

When features grow in number, you can group related Features into areas such as account, workout, record, and community. An area is a grouping for navigation and ownership. It is not a new Layer that every call must pass through.

Do not assemble all internal objects in one AppGraph file. Connect per-Feature assembly code and per-task Coordinators.

Do not merge logout, workout completion, and purchase into one giant Coordinator. Place coordination code in the scope that the task affects.

## 13. Keep the structure with code boundaries and a short document.

The location of changes by responsibility is as follows.

| Change | Where to look first |
|---|---|
| Screen display | Presentation |
| Input handling, work coordination, screen state | Application |
| Business conditions and calculation | Domain |
| Server, DB, device communication | Data |
| Execution order across multiple features | The matching Coordinator |
| Implementation wiring and creation scope | Component or DI module |

Keep internal implementation in folders and packages inside the Feature, and prevent outside references by the methods in §15. If split into build modules, hide it with access restriction (for example, Kotlin `internal`).

Record the following in `ARCHITECTURE.md`. If the document exists, edit it through an approved update (a document update task in the work plan, or a reflection approval after review). If it does not exist, record this item in the work plan, and create the document with separate approval. The absence of the document is not itself a violation.

- Feature boundaries and each Feature's public API
- Dependency rules
- Owner table: `state/resource | owner | creation | release | sharing scope | serialization boundary`
- The Coordinator list and each one's policy table (§10)

For a Feature that has a Controller or Coordinator, briefly record its responsibility, entry point, public API, and main flows.

## 14. Triggers for adding a split

Start the structure with the fewest parts. Add a split only when the triggers below become true, and leave the rationale in one line. If you cannot write the rationale, do not add it.

| What to add | Trigger | If the trigger is false |
|---|---|---|
| Domain | There are business rules or state transitions spanning multiple values | Handle directly in Application |
| I/O contract (interface) | It is an IO, device, or external service boundary (test isolation), or there is more than one implementation | Use the concrete class directly |
| Controller | State or resource use outlives the screen, or there is more than one caller | Store or Handler |
| Lease (there is one owner per resource regardless of the trigger, §9) | More than one call path starts and stops the same resource, and their lifetimes differ | One owner, without a lease |
| Coordinator | The work spans two or more Features and has an order or a failure policy | Handle inside that Feature |
| Public fact stream (Event) | Another Feature must receive that fact and do work | State stream only |
| Feature split | It has independent business rules and business data and can change without another Feature, or the same word is used with different rules | Split the objects inside the same Feature. If only the lifetime differs, split into a Controller and a session object |
| Area grouping | There are many Features and navigation is hard | Do not group |
| Build module (target) split | The platform or the chosen deployment method requires a separate target or module (for example, an App Extension that runs separately from the app, such as an iOS widget, share extension, or notification service extension — this is not Swift's `extension` syntax; an Android dynamic feature; code shared by multiple platforms), or another app or repository must depend on this code, or a boundary violation of the same kind that current checks did not block appeared twice in review, or several people split Features among them and the same file and build setting conflicts repeat. Build time is not a rationale — many small modules repeat setup, resource handling, and code generation per module, which makes the build slower. The number of Features is not a rationale either | Keep it as folders and packages inside one build module and guard the boundary with the §15 import check. Even when splitting, cut off only the part where the trigger applies. The first split is usually not a Feature but the owner of a shared resource that multiple Features use (`core`) |

## 15. How to check the rules

A rule is kept only when it has a check. Treat a check as valid only after you inject a violation on purpose and see it fail once.

For existing code, if you cannot set up the enforcement (module split, etc.) in this change, you can apply an auxiliary check temporarily. In that case, write down what the auxiliary check cannot catch, and when to move to enforcement.

Enforcement is a mechanism where a violation fails the build or the tests. An auxiliary check finds, by grep, the parts that enforcement cannot block.

Before splitting build modules (§14), the import check test is the enforcement for §4, §5, and §9. The test runner reads the source files and looks for forbidden package paths (for example, `com.example.running.application.`) in import lines or in the code body. It excludes package declaration lines. For violation injection, insert one forbidden import line and one line that references by fully qualified name without an import, and check that both fail. For the parts you split into modules, move to the build tool's module dependencies and access control. Do not split build modules just because you want to set up enforcement.

The reach of this check differs by language. In Kotlin and Java, a type in another package can be used only through an import or a fully qualified name, so finding both catches most cross-package references. The blind spots are workarounds that use the same package name, reflection, and types that are only inferred: a value whose type is never written (a callback parameter received as `it` and passed on, a `val` without a type) uses the type without naming it, so a text check cannot see it. Swift uses types in the same target without an import, so it cannot catch references between app code. System frameworks (`UIKit`, `SwiftUI`, `CoreBluetooth`, `CoreLocation`) are checked only in files that import them directly. Cases where members become visible through a bridging header, `@_exported import`, or another file's import are blind spots. So add `@_exported import` to the forbidden patterns, do not put owner-only frameworks in the bridging header, and also set up the raw API name check (auxiliary check). 
Where imports do not show the boundary (a single module or package, such as one Swift target), use a symbol check instead of an import check. Do not split modules only to get an import check.

1. Collect the top-level symbols (types, functions, variables, constants) each boundary declares: App, each Feature's `api/` contract files and entry files, each Feature Layer, and each `core` area. In a single module a top-level name is unique, so a name identifies its boundary.
2. In each file, look for those names as whole words, skipping comments, string literals, member access (`.name`), and argument labels (`name:`).
3. Fail when a name is used from a boundary that the §4 table does not allow.
4. Check the §5 extension rules with the same index: an extension of a type from another boundary that adds members visible outside the file fails, unless it only adopts an interface or protocol.

Write in the check what it cannot see: a value whose type is only inferred along a chain after it was obtained, and members added to shared types by extensions in boundaries the rule allows. When a violation of this kind actually slips through review, build a check on the compiler's symbol data (for example, the index store) for that rule. Name the tool and its command for each language in `ARCHITECTURE.md`. A rule that neither an import check nor a symbol check can enforce is written `enforcement not applied: <rule> — <reason>` in the change description and confirmed by review.

| Rule | Enforcement | Auxiliary check |
|---|---|---|
| §4 Domain references only what is allowed | One build module: an import check test that takes every reference in the files of the Domain folder (import lines and fully qualified names) and fails on any reference outside the allowed list: the Feature's own Domain package, the standard library, the values in its `api/` contract files, the libraries `ARCHITECTURE.md` lists, and `core/types`. A list of forbidden packages is not enough: it misses each Layer and library added later. If split into modules, limit the Domain module's allowed dependencies to the same list. Inject a reference to the same Feature's other Layers (`api/` entry files, Application, Data), to a `core` implementation, to an external SDK, and to a platform API, each, and confirm failure | In a single module without imports, the symbol check above catches Data and Presentation symbol references; framework use is caught by the import and raw API name checks |
| §4 Presentation references only Application contracts, Domain values, and the design system | One build module: an import check test that fails, in the files of the Presentation folder, on references to Data packages and to external SDK packages (the SDKs `ARCHITECTURE.md` lists as owned by Data or `core`). Inject one by import and one by fully qualified name for each, and confirm failure | A type that reaches the screen only by inference (§15 blind spots) is not caught; review the parameter types of screen functions and state classes |
| §4 Layer reference table | One build module with imports: the import check test above, one row per Layer and per `api/` file kind. Single module without imports: the symbol check above. Inject one forbidden reference per row (for example, Data → design system, Application → Data concrete type, Application → a `core` implementation, Presentation → `api/` entry file, `api/` contract file → Domain) and confirm failure | A value obtained through an allowed symbol and then used only by inference is not caught; review the types at the boundary |
| §1 `api/` file kinds | A test that every file in `api/` is a contract file or an entry file by the project's naming or folder convention, and that contract files reference only the Feature's own `api/` contract files and `core/types` | None |
| §5 Extensions across boundaries | Symbol check: an extension of a type declared in another boundary that adds members visible outside the file fails; adopting an interface or protocol passes. An extension of a language or platform type with members visible outside the file fails outside `core` | None |
| §9 Owner injection | None | A grep test for global-instance access to `core` shared resources (a `shared`, `default`, or `instance` accessor) outside `app/` assembly code |
| §4 Dependency direction | One build module: an import check test between packages (fails if `core` references upward, or a Feature references another Feature or App). If split into modules, the build tool's module dependencies (for example, Gradle modules, SwiftPM targets). Injecting a reverse reference must fail | In a single module without imports, the symbol check above |
| §5 No internal references to another Feature | One build module: an import check test that looks, in files outside the Feature, for imports of that Feature's internal folders (for example, `application`, `domain`, `data`). If a Feature is split into a build module, expose only the public API and the assembly entry point through the language's access control (for example, Kotlin `internal`, Swift per-target `internal`). Do not use an access level that opens wider than the Feature boundary you want to hide (for example, Swift `package` is also open to other targets in the same package) for hiding Feature internals. It must fail if App references a Feature's internal Controller or Repository implementation | In a single module without imports, the symbol check above |
| §9 Platform resource APIs only through the owner | An import check test that looks for platform framework paths (for example, `android.bluetooth`, `CoreBluetooth`, `CoreLocation`) outside the owner folder. Even if you split the owner into a build module, keep this check when the platform SDK is given to every module, as with Android's `android.bluetooth`, because module dependencies cannot block it. Use module dependencies instead only when the dependency can live in that module alone, as with a third-party SDK | A grep test that looks for raw API names (for example, `BluetoothLeScanner`, `CBCentralManager`) outside the owner path. It catches cases visible without an import through Swift re-export or a bridging header. The scope is the whole repo |
| §9 Lease (if present) | Test: when A and B are in use and A returns, B keeps working. It is also returned on failure and cancellation paths | None |
| §8 Same owner | Test: when a Coordinator ends work that a screen started, no session remains. An end when no session is running creates nothing | None |
| §3 Follow-up work after the save | Test: if the fake storage fails, follow-up work is called 0 times. A real-time warning goes out even when the fake storage is stalled | None |
| §10 Coordinator policy | A test for each cell of the policy table (failure, cancellation, timeout, duplicate request, a failing undo) for each Coordinator. The failing-undo test checks that both errors reach the caller. Also: a repeated request with the same task id joins the running task; the caller leaving does not stop it; a restart after a saved step completes or undoes the task | A grep test for swallowed errors in Coordinator files (`try?`, an empty `catch`) |
| §19 Written once | None | A check that fails when a change adds a run of lines another file already has (six lines is a workable length), and a list of repeats found elsewhere that is worked off in a change of its own |
| §11 Follow-up work that must run | Test: end the process after the save and before the follow-up work, restart, and it is processed. Processing the same fact twice gives the same result. A failure injected between writing the state and writing the pending record leaves neither written | None |
| §11 Boundary between subscription and unprocessed query | Test: a fact saved and published between subscription activation and the unprocessed query is processed without a restart. It is also processed when a dropped subscription reconnects | None |
| §16 Preemption (when a lease exists) | Test: when an exclusive lease preempts while an existing lease remains, the existing user is notified of the interruption, and it resumes by policy after the exclusive work ends | None |
| §11 Reprocessing after a processing failure | Test: after a transient failure followed by success without restarting the process, it becomes processed. A non-retryable failure is confirmed as a failed state | None |
| §11 Current value of the state stream | Test: a new subscription after the state changes receives the current value. It does not miss a change that happens while the subscription starts | None |
| §16 Serialization | Test (deterministic scheduler): even when the order of start, end, and connection-complete callbacks is interleaved, no session or resource comes back to life after the end | None |
| §16 Cancellation | Test: a success callback that arrives after the call is cancelled leaves no resource. Cleanup runs to the end even after a timeout | None |
| §16 Lease compatibility (when a lease exists) | Test: compatible leases work together. Incompatible leases are handled by the defined reject, wait, or preempt rule | None |
| §16 Availability change | Test: if permission or radio power is lost during connect, scan, or reconnect, platform calls stop and the blocking reason is emitted. When it recovers, it resumes by the defined policy | None |
| §16 Process exit and restoration | Test: after the process exits during execution and relaunches, it matches the stored intent and confirms resume or stop. After the exit, `stop()` releases the resume intent. Verify platform restoration launches (for example, iOS BLE state restoration: launch without a screen, race between a restored connection and a normal request) in the target runtime environment. For the parts that cannot be reproduced automatically, write a manual procedure and an owner that fit the operating environment, and require real-device verification only for behavior that can be confirmed only on a real device | None |
| §16 Background execution conditions | Test: if the execution condition cannot be secured, it rejects the start or converts it to a scheduled task. Verify the save, stop, and resume policy at the end of an execution opportunity in the target runtime environment. Automate what can be reproduced automatically, and for the parts that cannot be reproduced, write a manual procedure and an owner that fit the operating environment | None |
| §17 Runtime boundary contract | Generate the code for both sides from one contract definition. If no generation tool exists, add a contract test that checks the contract definition against both implementations. Injecting a direct call outside the contract must fail the build or the tests | Allow runtime boundary API calls only inside generated code, or inside a boundary adapter verified by a contract test against the single contract definition. A grep test that looks for direct calls outside this allowed path (for example, a manual channel call in screen code). Check that it fails when a call is inserted outside the allowed path |
| §17 Owner's runtime | Test: at each entry point the task needs (including entry points with no UI runtime), the owner and the Coordinator work. Even with several runtimes or processes, the same resource never gets two owners | None |
| §17 Behavior match across implementations | A shared scenario test that runs the same scenario (input order and expected state) on each implementation | None |
| §18 Boundary log | Block, in the assembly code, any exposure of a public API that does not go through the log wrapper. Test: running one flow with fakes produces the expected boundary logs in order with the same correlation id, and sensitive fields are masked. Even when the same operation on the same target runs concurrently or is retried, the call and the result can be told apart | A grep test that looks, in boundary files, for direct calls to a logging API outside the shared log function |
| §11 No global EventBus | None | Define the list of global event distribution means the project uses, and run a grep test that looks for places that publish app-wide through those means (for example, a global SharedFlow, NotificationCenter, an event bus library) |
| §14 Trigger | None | Cannot be checked. Write a one-line rationale in a change that adds structure, and check it in review |

## 16. Behavior contract of a resource owner

The owner of a long-lived resource where the platform intervenes, such as BLE, location, and background work, defines the six items below (lease compatibility only when a lease exists), and records them in the owner table (§13) and in tests (§15).

**Serialization.** Gather the paths where commands, platform callbacks, and timers change state into one execution boundary inside the owner (a single dispatcher, an actor, etc.). The owner must be able to accept an end request even while it waits for long I/O. When it applies an I/O result, check the task identifier or generation, and a late callback from a task that has ended or been replaced does not change state.

**Cancellation.** In the contract, distinguish three things for a resource task API: the caller cancelling its wait, a request to cancel the actual work, and the actual end being complete. Even if the caller cancels or a timeout occurs, the owner cleans up late success callbacks and leftover resources. Caller cancellation does not interrupt the cleanup for the last lease. For work that cannot stop immediately (a firmware update step, etc.), write the safe stop point and the resource occupation in the meantime.

**Lease compatibility (when a lease exists).** A lease holds the target and the needed operating conditions (scan filter, connection, exclusivity). The owner defines the merge rule for requirements that can be satisfied at the same time, and the reject, wait, or preempt rule for requirements that cannot. Work that needs exclusivity, such as a firmware update, receives an exclusive lease. An owner with no lease handles a start request that arrives during exclusive work by the defined reject or wait rule. When it preempts, the owner notifies the existing users of a stop or wait state, and starts the exclusive work after it ends or resets the actual resource operation. Write in the preemption policy whether to keep or invalidate the existing leases, and whether to resume after the exclusive work ends.

**Availability change.** The owner observes permission revocation, radio power off, and platform restrictions separately from leases. When execution becomes impossible, it stops retries and platform calls, keeps the task intent, and emits the blocking reason as state. Decide per task whether to resume automatically or ask the user again when it becomes possible again.

**Process exit and restoration.** For work that continues beyond process exit, store the task identifier, the user and device identifiers, the resume intent, and the progress information needed for recovery. Do not restore connection state and leases from stored values. In the new process, the owner matches the stored intent against the actual platform state and confirms resume or stop, and does not start a new connection to the same resource before that match finishes. Do not assume cleanup callbacks run at process exit. When the platform relaunches the app while restoring resource state (for example, iOS BLE state restoration), create the owner at the app launch entry point with the same restoration identifier, and connect the restored state to the same owner as the normal path.

**Background execution conditions.** A live object or a held lease does not guarantee platform execution time. For each task that continues in the background, write the execution method the platform allows and its conditions (for example, Android services and scheduled execution, iOS background modes), and start only after you secure the conditions. If you cannot secure them, reject the start or switch to an allowed method (a scheduled task, etc.). Define the save, stop, and resume policy for when the execution opportunity ends.

## 17. Runtime boundary

If one app has two or more runtimes (for example, a cross-platform UI runtime and native, shared code and platform code, a WebView, a separate process or extension), follow these rules.

- A call that crosses a runtime boundary goes only through a contract designated as public to the outside (a Feature public API (§5), a `core` shared technical contract (§2)). Define that contract's serialization format at the boundary and do not expose internal implementation objects. Do not move the ownership of a contract or business data just because it crosses a runtime.
- Define the contract in one place and generate the code for both sides. Do not keep a contract that is matched by hand on both sides. If no generation tool exists, keep one contract definition and a contract test that checks both implementations against it.
- Translate values and errors that cross the boundary at the boundary. One runtime's types or error format do not leak into the other's internals, and errors cross only in the format the contract defines.
- Decide the placement of the owner (§9) and the Coordinator (§10) by the execution entry point and the retention scope of the work that uses that state or resource. If the work also runs at an entry point where the UI runtime does not start, such as background relaunch, platform restoration, or push and scheduled tasks, place it in the runtime that is alive at that entry point (§7, §16). An object needed only by screens can live in the UI runtime.
- If several runtimes or processes control the same state or resource, state explicitly the execution location and the access path of the owner that holds authority. If there is no common execution location, define an ownership transfer or an exclusive use policy, and do not treat the objects each process created as the same owner. A request from an entry point that cannot reach the owner is handled by the defined wait, reject, or schedule policy.
- If more than one piece of code implements the same contract (per-platform or per-runtime implementations), check with a shared scenario that they behave the same.

## 18. Boundary log

You can narrow down the location of a problem only when the input and output at a boundary are visible. Define the place and the format of the boundary log, and do not rely on people or agents to remember to write it.

- **Place.** The entry and exit of a public API (including runtime boundaries), a Bridge, each step of a Coordinator, and the external calls and callbacks of a resource owner. Leave a log at these points even if they are in a Feature's internal implementation (for example, a dedicated adapter in a Feature's Data). Do not leave logs for internal calculation that is not a boundary, or for ordinary object calls. Do not move the ownership or location of an object in order to leave a log.
- **Format.** Time, boundary name, direction, operation, correlation id, target id, result, and elapsed time. The correlation id distinguishes one request or one task execution, and travels with it along the related boundaries. Keep session, device, and record ids separately as target ids. If you must distinguish parallel operations and retries within the same execution, also record a sub-operation id and an attempt number.
- **How to write.** Code generated from the contract, or a public API wrapper, leaves the log. A Bridge, Coordinator, or owner that cannot be wrapped in a wrapper leaves it through a single shared log function.
- **High-frequency paths.** Do not log every time for frequently passing values such as sensor samples and location updates. Log only state transitions and periodic summaries.
- **Sensitive information.** Mask or hash location coordinates, user identifiers, and credentials in the log function. Do not leave this to the caller.
- **Level.** Define the level per build type (development, release), and define which boundaries still log in release.

## 19. Write a shared thing once

What two Features both need is written once.

- **A technique** (file storage, an id source, a clock, an HTTP client, pagination, input validation that knows no business rule) goes in `core/<technology>`. Each Feature uses it; none copies it.
- **A business rule** has one owning Feature. Another Feature that needs the answer asks through the owner's public API. Do not move a business rule to `core` to remove a duplicate: `core` then knows a Feature.
- **A test double** (a fixed clock, a sequential id source, an in-memory store, a temporary folder) lives once with the tests (F9).

Three things make this hold in practice.

1. **Say where it lives.** When a shared piece is first created, add one line to `ARCHITECTURE.md`: what it is, its path, and that it is used and not copied. A general sentence ("shared code goes in core") does not prevent the copy; a line that names the file does.
2. **Move every user.** When a second copy is found and the code moves to the shared place, every user of the old copies moves in the same change. Leaving the oldest Feature on its private copy trades one duplicate for an inconsistency: the Features no longer have one shape.
3. **Tidy in a change of its own.** A repeat noticed outside the task at hand is recorded, not fixed in passing. A repeat the current change is about to add is different: use the existing code instead.

Two things that look like duplicates are not: two Features using the same word with different rules (§14, Feature split), and code that is alike today but changes for different reasons. Write the reason in one line when you keep such a pair.

## 20. Give each part one concurrency isolation.

Concurrency errors are where a model is most tempted to silence the checker instead of fixing the structure. State the isolation of each part, so the fix has one place.

| Part | Isolation |
|---|---|
| Presentation, Store | The UI thread (`@MainActor`, `Dispatchers.Main`) |
| Domain | Immutable values that are safe to share (`Sendable` value types, `data class` with `val`); no isolation needed because it does not suspend (§4) |
| Controller, Coordinator, resource owner | Serializes its own state: an `actor`, a lock, or one dispatcher. Reads of its state go through its methods or its state stream |
| I/O contract | Callable from any isolation (`Sendable` protocol with `async` methods, `suspend` functions) |
| Data, `core` | Whatever the contract states; internal mutable state is behind the owner's serialization |

When the checker reports an isolation error, find the owner of the value and fix it there: move the state into the owner, pass a value instead of a reference, or mark the contract. Do not silence it: `@unchecked Sendable`, `nonisolated(unsafe)`, `Task.detached` to escape an actor, `GlobalScope`, `runBlocking` on the main thread. A silencing form needs a one-line reason in the code and an entry in `ARCHITECTURE.md`; the `avoid` line fails on any other.

An actor serializes calls but not a sequence of calls: state can change at every `await`. Check and act in one method without a suspension between them, or re-check after it (P1).

