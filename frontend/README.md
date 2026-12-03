# ARRRO Live Experiment Dashboard

React + TypeScript + Vite front end for **ARRRO** (risk-aware task-offloading scheduler for unreliable edge nodes), styled with the Foundry Bronze instrument palette (`src/theme/tokens.css`).

## Features

- **Real image conveyor belt**: Streams MVTec AD bottle images from the orchestrator (`/image/{path}`) or bundled sample photos, showing task state, destination node, scanning animation, `PASS`/`DEFECT` (`defective_pred`), deadline status, and prediction mismatches.
- **Scheduler topology & interactive node cards**: Custom SVG topology and per-node trust rings, CPU/RAM gauges, report freshness, and derived current tasks.
- **Strict Scheduler vs Inspector separation**: Scheduler view strips all `fault_injected`, `fault_cleared`, and `ground_truth_observed` data from visuals, story captions, and timeline markers. Inspector view reveals ground-truth telemetry and `STALE` / `LIE` / `OVERLOAD` fault controls.
- **Six-stage strip & Story mode**: Live `01 REPORT` → `06 LEARN` progression and deterministic event captions.
- **Why this node?, Deadline rings, Learning panel**: Real candidate objective breakdown (`placement_decided.candidates`), experiment/replay-clock deadline rings, and per-node trust/error charts.
- **Event-sourced Replay scrubber**: Seek across recorded or saved comparison runs and reconstruct every view up to the selected timestamp.
- **Plain vs ARRRO Comparison, Final Results & Verdict, How It Works**: Back-to-back comparison metrics, `/stats/verdict` 95% CI integration (`"Needs more seeds"` when unavailable), and interactive step-by-step architecture diagram.

## Prerequisites

- Node.js 20+ (verified with Node v24.16.0)
- Optional for Live mode: running ARRRO orchestrator (`http://localhost:8000`) and four edge nodes (`node-a..d`).

## Quick Start

```powershell
cd frontend
npm.cmd install
npm.cmd run dev
```

Open `http://localhost:5173`. By default the app starts in **Sample Run (Development Data)** mode using the recorded log from `results/comparisons/cmp-1796241924494`, so it works without the backend.

## Connecting to the Live Backend

Start the Docker Compose stack from the repository root:

```powershell
docker compose up -d
```

In the dashboard top bar, switch to **Live Backend** (`http://localhost:8000`), choose the `docker (node-a..d)` or `local (localhost:8001..4)` node preset, and click **Start**.

## Scripts

- `npm.cmd run dev` — start Vite dev server on port `5173`
- `npm.cmd run build` — run `tsc -b && vite build`
- `npm.cmd test` — run unit tests (`node --test src/store/eventReducer.test.ts`)
- `npm.cmd run preview` — preview production build

