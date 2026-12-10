<!-- Managed by jay-architecture plugin (source: pdev-jay/architecture) -->
Apply these rules when working in any project that has `ARCHITECTURE.md` or follows the `app/` + `features/` + `core/` layout.
When a task matches a row in "Read the guide when the work..." below, load the `architecture` skill and read ONLY the matching `§` section of `references/guide.md`.

# Structure rules

One page. Each row is a rule: when it applies, what to do, and what checks it. The reasons and worked examples are in `guide.md` (§ numbers); read a section only when its row applies to the work.

**Precedence.** A project's `ARCHITECTURE.md` and its measured conventions come first; these rules fill what they leave open.

**What makes rules hold.** In order of strength: a check that fails (an `atlas` line, a test), an example file to copy, one line in the project's own folder and file names. A general sentence is the weakest. So a project restates the rules that apply to it in its `ARCHITECTURE.md` in about forty lines, puts every rule a machine can check into the `atlas` block, and adds one line each time a new kind of code or a shared piece first appears (R17, R19).

"Checked by" names the `atlas` line where one exists (`layer`, `across`, `area`, `keep`, `limit`, `avoid`, `testonly`, `tested`, `repeat`, `kind`), else a test, else review.

## Boundaries

| | When | Do | Checked by |
|---|---|---|---|
| R1 | Always | Three top-level areas: `app/`, `features/<Feature>/`, `core/`. Group code by Feature. Inside a Feature: `api/`, Presentation, Application, Domain, Data. Create only the Layers needed. The unit is a folder or package; a build module only by its split trigger. (§1, §14) | `features`, `layer`; a file with no place fails |
| R2 | Any reference | Only `App → Feature api`, `App → core`, `Feature → core`. A Feature references no other Feature, not even its `api/`; App's Bridge connects them (R4). `core` never references upward. (§2, §4) | `layer`, `across`, `area` |
| R3 | Any reference inside a Feature | Each part references only its list; anything else is a violation, whatever Layer or library it is. (§4) <br>• `api/` contract files: its own `api/` contract files, `core/types`. <br>• `api/` entry files: every Layer of its Feature, `core`; their public signatures expose no Data or internal concrete type. <br>• Presentation: its Application's state and input contracts, its Domain values, its `api/` contract files, `core/designsystem`, `core/types`. Application converts SDK and Data types first. <br>• Application: its Domain, its `api/` contract files, the I/O contracts it defines, `core/types`, `core/concurrency`, `core` shared-resource contracts. Not a Data concrete type, not a `core` implementation. <br>• Domain: its Domain, the values in its `api/` contract files, the standard library, the pure libraries `ARCHITECTURE.md` lists, `core/types`. Synchronous calculation: no suspension (`async`), no I/O contract, no reading of the clock or settings; time, settings and data arrive as values. <br>• Data: its Application (to implement its contracts), its Domain, the values in its `api/` contract files, `core` except `core/designsystem`. Data does not implement a contract in `api/`. | `layer` with a per-part allow list; `avoid async in Domain` |
| R4 | One Feature needs another | The consuming side defines the read or request contract it needs in its `api/` contract file; App's Bridge implements it by calling the other Feature's `api/`. A value the outside sees is defined once in an `api/` contract file, and the Feature's own Layers use that same value. Place every contract by who implements it: one its own Data implements lives in Application (in the file that uses it, or one file named after it when several use it); one a Bridge implements lives in an `api/` contract file. No `ports/` folder. Work with an order or a failure policy goes to R13, never Feature to Feature. (§4, §5, §11) | `across` (App reaches only `api`) |
| R5 | A technique is shared | Storage, concurrency, design system, HTTP client, clock, device resources go in `core`; the list is an example. `core/types` holds only identifiers and unit values with no behavior; a type with business rules stays in its Feature. A shared resource in `core` exposes no platform SDK type in its public signatures. An adapter one Feature uses stays in that Feature's Data. Business rules and business data stay with their Feature. (§2) | `area core … shared` |
| R6 | Wiring objects | A Feature assembles its own internals through its `api/` entry files; App calls them and never creates a Feature's internal object. No class that only forwards calls; a Bridge that translates types at a Feature boundary is the exception. Do not add members visible outside the file to a type declared in another boundary; adopting a protocol or interface is allowed. Members added to language or platform types and visible outside the file live only in `core`. (§1, §5, §6, §11) | Symbol check (§15); review |
| R7 | A call crosses a runtime boundary (UI runtime and native, shared and platform code, processes) | Only through a Feature public API or a `core` contract. One contract definition; generate both sides, or cross-check with a contract test. Place owner and Coordinator by the entry point and retention scope. (§17) | Contract test; a grep test for direct calls outside the adapter |

## Ownership and lifetime

| | When | Do | Checked by |
|---|---|---|---|
| R8 | State or a resource exists | Exactly one owner. Only the owner changes it or calls the platform resource API; others ask through its methods. A shared resource's owner lives in `core`; a resource one Feature uses is owned by that Feature's Data adapter. Users receive the owner through their constructor, not through a global instance. (§9) | `keep <platform API> out of <everything but the owner>`; review |
| R9 | Choosing a lifetime | A Store lives as long as its screen, a Controller as long as the state and resources it owns, a session object as long as its task. Outlives the screen, or two callers: a Controller (the Feature's own for single-Feature work, App's Coordinator only for R13 work). Work that must survive its caller is created and owned by that owner, never by the caller. (§1, §7, §9) | Review |
| R10 | Two callers control one task | They connect to the same owner. No new owner or session to end the task. (§8) | Test: ending from another caller leaves no session |
| R11 | Using a resource | Through its single owner. Add a lease only by its trigger; tie it to the task or session; return it on failure and cancellation. (§9, §14) | Test: A returns, B keeps working |
| R20 | Code runs concurrently | Each part has one stated isolation: screen state on the UI thread; Domain values immutable and safe to share; an owner serializes its own state (an actor, a lock, one dispatcher). Fix an isolation error at the owner; do not silence the checker (`@unchecked Sendable`, `nonisolated(unsafe)`, `Task.detached`, `GlobalScope`, `runBlocking`). (§20) | `avoid <silencing forms>`; review |

## Flow

| | When | Do | Checked by |
|---|---|---|---|
| R12 | A confirmed result has follow-up work | Run it only after the save succeeds, never when it fails; a failed save leaves the state as it was. A failed follow-up does not undo the confirmed save. Follow-up work that must run is left as a pending record saved atomically with the confirmed state (one DB transaction, or one file written atomically; if the store cannot, change the store) and retried (§11). A step whose failure must cancel the whole task is not follow-up work but a step before confirmation; write it that way in the Coordinator's step table. A real-time warning does not wait for the save. (§3, §9, §11, §16) | Test: storage fails, follow-up runs 0 times |
| R13 | A task spans Features and has an order or a failure policy | One per-task Coordinator, through public APIs, holding no business rule. It states the order and, per step, what happens on failure, cancellation, timeout, and when an undo itself fails. It undoes earlier steps through the same APIs and reports both failures when an undo fails; it never drops an error. It owns the task's lifetime: a duplicate request joins the running task (the key is taken before the first suspension); the caller leaving (a screen closing) does not cancel it, only an explicit cancel does; progress needed to finish or undo is saved, so a relaunch resumes it. (§10, §12, §16) | `tested <Coordinator files>`; `keep <error-swallowing forms> out of App`; one test per cell of the policy table; tests for a duplicate request and for the caller leaving |
| R14 | Features communicate | State is observed, a Command is called directly, an Event is a fact stream emitted by its owner. No global EventBus. (§11) | A grep test for app-wide publishing |
| R15 | Follow-up work must run | Do not leave it to stream reception alone. (§11) | Test: exit after the save, restart, it is processed once |

## When changing

| | When | Do | Checked by |
|---|---|---|---|
| R16 | A public API, Bridge, Coordinator or resource owner | Leave a boundary log in the defined format, written by generated code, a wrapper, or one shared log function that masks sensitive fields. (§18) | Test: one flow gives the expected logs in order |
| R17 | Creating a Domain, I/O contract, Controller, lease, Coordinator, public fact stream, Feature, or area grouping; or the first code of a kind `ARCHITECTURE.md` does not place (first network call, first scheduled job, first screen) | Leave its trigger and a one-line rationale; without one, do not create it. For a new kind, record in one line where it goes and which file is its example. (§14) | `kind` line added; review |
| R18 | Establishing a rule | Set up its check with it. Where imports show the boundary, the compiler and linters enforce it; where they do not (one Swift target, one package), the symbol check by declared top-level names does. Do not split modules only to check. Inject a violation once and see it fail. (§15) | The check itself |
| R19 | Two Features need the same thing | Write it once. A technique: `core`. A business rule: its owning Feature, others ask through its API. Moving a copy moves every user in the same change. Record what it is and where it lives in `ARCHITECTURE.md` when first created. (§19) | `repeat`; the tidy list |

## Folders and files

| | When | Do | Checked by |
|---|---|---|---|
| F1 | Adding a folder | One of three shapes: `features/<Feature>/<layer>`, `core/<technology>`, `app/`. A layer folder only when that responsibility exists. | `features`, `area`; a file with no place fails |
| F2 | Offering something outside a Feature | Through its `api/` folder, which holds two kinds of files: contract files (the public API others call, contracts a Bridge implements, public values) and entry files (factories, screen entry points). Only App references it. The Feature's own Layers use its contract files as R3 lists (Domain and Data only their values), never its entry files. | `across`; a test that every `api/` file is one of the two kinds |
| F3 | Tempted by `utils`, `helpers`, `common`, `misc`, `shared` | Do not. Shared technique: `core/<technology>`. A helper one Feature uses: that Feature's layer. | A file with no place fails; `avoid` |
| F4 | Writing a file | One main type per file. Types that only serve it (its input, result, options, props, the contract it consumes) stay in the same file. File name matches the main type. | `limit`; review |
| F5 | Splitting | Write one line saying why. No file that only forwards calls. Not only to reduce line count. | Review |
| F6 | Behaviour must vary | In order: fix it at the owner where the cause is; name a business variation as a Domain rule or strategy type; two or more modes: an enum or sealed type. No boolean parameter that serves one caller. | Review of new boolean parameters |
| F7 | A temporary flag | One owner reads it. Write the condition for removing it. Call sites do not read it. | Review |
| F8 | Adding subfolders | Group by concept (`core/ble/scan`), not by kind (`models/`, `interfaces/`). Merge duplicates instead of filing them. | Review |
| F9 | A test double (fake, stub, fixed clock, in-memory store) | Once per contract, in the tests' shared support folder. Not in production source, not copied into each test file; one used by a single test file stays private to it. | `testonly` |

## Split triggers

Start with the fewest parts. Add one only when its trigger is true, and write the reason in one line.

| Add | Trigger | Otherwise |
|---|---|---|
| Domain | Business rules or state transitions spanning several values | Handle in Application |
| I/O contract | An IO, device or external-service boundary, or more than one implementation | Use the concrete class |
| Controller | State or resource use outlives the screen, or more than one caller | Store or Handler |
| Lease | More than one path starts and stops the same resource with different lifetimes | One owner, no lease |
| Coordinator | Work spans two or more Features and has an order or a failure policy | Handle inside the Feature |
| Public fact stream | Another Feature must receive the fact and act | State stream only |
| Feature | Independent business rules and data that can change without another Feature, or the same word used with different rules | Split objects inside the Feature |
| Area grouping | Many Features, navigation is hard | Do not group |
| Build module | The platform or deployment needs a separate target, another app or repo depends on the code, the same boundary break got past the checks twice, or people keep colliding on the same files. Not build time, not the number of Features. | Folders in one module, guarded by the checks |
| File | Layers are mixed in it (split now), or two independently used public types, or over the line limit with two reasons to change | Keep one file |
| Subfolder | A layer folder is over the file count (default 15) and its files group into sub-concepts | Do not split |
| `core/<technology>` | A new technology arrives | — |

## Bug-fix execution rule (enforcing F6, R8, R13, S2, P3)

Apply this checklist before editing code for any bug or behaviour change:
1. **Preserve `features/*/api/` public contracts (`R2`, `F2`)**: Do not break or delete functions/types exported by `features/*/api/` that `app/` or tests call.
2. **Delete internal band-aids instead of adding `if/else` (`S2`, `F6`)**: Inside a Feature (`application/`, `domain/`, `data/`), delete obsolete mode branches, duplicate caller-side checks, and one-caller workaround flags instead of piling on new `if/else` conditions (before applying `F6` enum modelling, verify both modes actually need to exist).
3. **Fix at the single owner (`R8`, `R4`)**: Never duplicate another Feature's business rule with string checks in a consumer Feature; delegate through the injected contract (`app/` Bridge) and fix the rule in its owning Feature.
4. **No keyword mode-guessing, no derived mutable fields (`P3`), no error-swallowing sentinels (`R13`)**: Do not guess execution modes from natural-language keywords (`in text` / regex word lists); compute derived counts from the source collection instead of maintaining redundant counters; validate inputs at the boundary and raise explicit errors instead of returning `0`/sentinel values.

## Patch and risk patterns

Check these when writing and when reviewing a change. The tests were green when each of these defects surfaced.

| | Trigger | Failure | Check |
|---|---|---|---|
| S1 Pile-up | A large block added to one file, or a large file keeps growing | One file, several responsibilities | Does the addition belong to the file's responsibility? Do not split for the number alone. |
| S2 Flag patch | A new boolean, mode flag or special case that one caller uses | The symptom is avoided, branches pile up | A finding only with the alternative location: the owner where the cause is |
| P1 Checked ≠ used | A limit, budget or permission is checked on one value and another is recorded | Check passes, record exceeds the limit | One test compares both values, just above and just below the boundary, through the real entry point |
| P2 Invalidated resource | A counted resource becomes invalid through another state change | The dead item holds the limit and cannot be released | Issue, invalidate by the real change, reissue up to the limit; a failed issue changes nothing |
| P3 Derived state | A decision reads an explicit field that is derived from raw data | The raw data changes the result while the field stays the same | Hit the decision with input where only the raw data changes |
| P4 Undo | Undo, redo or rollback restores a set that has properties beyond its content (order, reserved ids, selection) | Content restored, order or ids not | Set the property to a non-default value; compare across change, undo, redo, and save and reopen |

A defect of a new class that review reproduces, and that can be described as a boundary shape, is proposed as a new row here.

## Read the guide when the work…

| …does this | Sections |
|---|---|
| creates or changes a resource owner, lease, start and stop, callback, cancellation, preemption, availability, background behaviour | §7–9, §16 |
| writes concurrent code, or meets an isolation error | §20 |
| decides the relaunch or restore path, or when objects are created and released | §7, §16 |
| handles saving and follow-up work, or a pending record | §3, §11 |
| creates or changes a state stream, fact stream or Command contract | §5, §11 |
| creates a task that spans Features, or a Coordinator | §10, §12 |
| adds or rewires a Feature-internal object, I/O contract, adapter, `api/` file or assembly | §1, §2, §4–6 |
| adds an extension to a type declared elsewhere | §5 |
| splits a module, Feature or Layer | §2, §4, §14 |
| creates or changes an owner, public API, Bridge or Coordinator | §13, §18 |
| crosses a runtime boundary | §5, §17 |
| writes storage, ids, time, validation or a test double another Feature already has | §19 |
| sets up or changes a check | §15 |
