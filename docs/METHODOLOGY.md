# Development Methodology

## 1. Software Development Lifecycle (SDLC)

FreshTrack follows an iterative, incremental pilot plan. Phase 1 assigns weeks 1–2 to requirements, weeks 3–4 to the prototype station, weeks 5–8 to the dashboard and reports, week 9 to testing, weeks 10–11 to installation and evaluation, and week 12 to handover. Lab 8 exercises the source-control and delivery workflow on a simulated application.

**Planning and tracking.** Record a concrete task as a GitHub issue. For this lab the issue requests the component inventory, architecture, methodology and README index together. Link the documentation PR to its actual issue number. In the group’s project board, when used, prioritize issues and move them from To do to In progress to Done. The Phase 1 plan calls for a weekly review of work, cost and risks.

| Phase 1 responsibility | Assigned team member |
| :--- | :--- |
| Project scope, schedule, restaurant contact and final acceptance record | Vince Pagaddut (PM) |
| System architecture, device interface, inventory database and application development | Abdu-Rahman Barkhad (DEV) |
| Test planning, integration testing and workflow evaluation | Seif Al Qutob (QA) |
| Reporting, documentation, procurement and user instructions | Esteban Pedroza-Bolduc (DOC) |

These are the project’s planned responsibilities. Actual Lab 8 authors and reviewers are identified by their GitHub activity.

## 2. Version Control & Branching Strategy

Use GitHub Flow. Keep `main` runnable. Create a short-lived branch from up-to-date `main` for each change. The first required branch is `feature/add-documentation` for the initial README. After the first merge, use `docs/architecture-and-methodology` for the three specifications and README index. Other changes may use `feature/*`, `fix/*` or `docs/*`.

Use short, descriptive commits, for example `Docs: add initial README`, `Fix: reset low-reading sequence after a fault` or `Test: cover stale recommendation`. Push the branch, open a PR, review the diff, merge and synchronize local `main`. Include the real `Closes #N` in the documentation PR to close its related issue.

## 3. Code Review & Definition of Done (DoD)

1. The affected workflow runs locally and core unit and integration tests pass.
2. The author checks the changed behaviour and updates the README or relevant specification.
3. A reviewer inspects the PR diff. For a rule change, check its boundary and failure case. For documentation, follow its links and preview the Mermaid diagram.
4. The PR is merged into `main`. The team verifies linked issue status and removes the merged branches as directed by the handout. Record evidence from the actual repository.

## 4. Testing & Quality Assurance Strategy

**Unit and persistence testing.** Use Python `unittest` with a controlled clock and a temporary SQLite file. The scenario target is coverage of each implemented FR1–FR4 business rule, both sides of the stale boundary and each supported role. The suite covers 20 scripted alert sequences, ten stock/target pairs, ten entries of each type, five CSV datasets, reopen persistence and concurrent retries. The project does not report an instrumented line-coverage percentage.

**Integration and system testing.** Run `py -3.12 -m unittest discover -s tests -v`. The HTTP cases exercise the real controller, cookies, JSON, permission failures and CSV bytes. Use the optional live-TCP mode in the README to repeat them over localhost. For the final handoff, build and run the Docker image, open the dashboard, send two low readings, log waste and check the CSV. Repeat startup from the pulled Docker Hub image. The Phase 1 hardware-accuracy, three-user network performance, backup recovery and restaurant timing trials remain pilot acceptance work.
