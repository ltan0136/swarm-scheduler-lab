<p align="center"><a href="README.md">简体中文</a> · <strong>English</strong></p>

<h1 align="center">
  <img src="assets/swarm-scheduler-lab-wordmark.png" width="620" alt="Swarm Scheduler Lab — Two ants hold up the title and a Gantt chart">
</h1>

Which approach finds better job shop scheduling rules under the same limits on candidate evaluations and model calls — a single agent, several independent agents, or cooperating groups?

Swarm Scheduler Lab studies **constrained search for dispatching rules**. Agents propose weights in a JSON object with a fixed set of fields. A trusted local program runs each policy, and an independent validator checks the schedule and recomputes its makespan. The CPU scores candidates in batches, so individual scheduling decisions require no model calls.

**The default mock backend runs entirely offline. Mock results demonstrate that the pipeline works. They provide no evidence that LLM swarms are effective or that cooperation helps.** The experiment assumes no winner, and a single small run cannot support general conclusions.

## Quick start

The verified environment uses Linux and Python 3.12. Direct dependencies include JobShopLib 1.7.2, OR-Tools 9.12.4544, Matplotlib 3.11.2, and jsonschema 4.26.0. The full set of installed versions is in `requirements-lock.txt`. The OR-Tools version falls within JobShopLib’s supported range.

Run these commands from the repository root.

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-lock.txt
.venv/bin/python -m pip install --no-build-isolation --no-deps -e .
.venv/bin/swarm-scheduler-lab smoke --output results/smoke
```

The `smoke` command runs a small end-to-end experiment with the mock backend. It generates training and held-out data, runs the three agent methods and three baselines, checks schedules, solves the instances independently for reference, saves raw results, and produces plots and a report. No API key, GPU, or external service is required.

Use the following command to run the default 6×6 experiment with multiple search seeds.

```bash
.venv/bin/swarm-scheduler-lab run \
  --backend mock --methods all --seeds 7 19 \
  --train-count 8 --test-count 8 --jobs 6 --machines 6 \
  --max-calls 12 --max-tokens 24000 --max-output-tokens 512 \
  --max-evaluations 15 --workers 1 --solver-time-limit 2 \
  --output results/demo
```

### Output directories and interrupted runs

If you omit `--output`, each `run` or `smoke` invocation creates its own directory under `results/` and prints the absolute path at startup. If you specify a directory, it must be new or empty. Only one CLI process can write to a given directory at a time.

`progress.json` records the original configuration, runtime environment, and data fingerprints. Each time a search finishes for a seed and method, the program writes its result atomically to `checkpoints/`. To resume after an interruption, use the same source code, dependencies, and data configuration.

```bash
.venv/bin/swarm-scheduler-lab resume results/demo
```

A resumed run reuses completed results and continues unfinished methods with the original configuration. A method interrupted mid-search starts over. If the method already sent requests to a real model, you may be billed again for those requests. Call counts and timings cover the saved methods and the work completed during the resumed run.

Held-out evaluation starts only after all searches finish. If final evaluation is interrupted, resuming recomputes the reference solutions and held-out metrics. The program writes `results.json` before it generates plots. When final results already exist, `resume` reads them directly and regenerates the report.

To rebuild a report from saved JSON without searching or calling a model, run the following command.

```bash
.venv/bin/swarm-scheduler-lab report \
  --input results/demo/results.json --output results/demo
```

Run the tests with this command.

```bash
.venv/bin/python -m pytest -q
```

CI uses the same installation, test, and offline smoke commands. It saves the smoke output for inspection and never reads credentials for real models.

## Reschedule after a machine becomes unavailable

```bash
python -m swarm_scheduler_lab.reschedule --at 15 --machine 2 --duration 18 > repair.json
```

The default is FT06 dispatched by shortest processing time. Supply `--input plan.json` with an `instance` and optional existing `schedule`, or use `--policy policy.json` to dispatch with frozen search weights. Machines are zero-indexed.

Started operations stay fixed. Maintenance waits for the current operation to finish. Compare a delay-only plan preserving sequences with a CP-SAT replan minimizing makespan, then the number of changed starts. Both are independently checked against the original constraints, history and outage. The JSON lists changes and the effective downtime. If the solver finds no incumbent in time, use the verified delay-only plan. This models non-preemptive maintenance. Reordering may also improve the original plan independently of the outage.

## Experimental design

Each job consists of operations that must run in order. Each operation has a designated machine and a positive integer processing time. Operations on the same machine cannot overlap. The objective is to minimize the **makespan**, the time at which the last operation finishes.

During search, each candidate policy runs only on the training set. The objective is the mean makespan across all training instances, with lower scores preferred. After search, each method freezes its best policy by training score. The program then evaluates each policy separately on the training set, the held-out test set, and the FT06 benchmark. Test data, FT06 scores, and solver references never enter agent prompts, candidate selection, or migration between groups. The final plots also use training scores to choose which winning method to display.

### Three ways to organize search

| Method | History and feedback | Default generation budget | Information exchange |
| --- | --- | --- | --- |
| `single` | One agent searches sequentially using its own history | Up to 12 calls | None |
| `independent` | Groups A, B, and C each have one agent and maintain their own histories and best policies | Up to 4 calls per group, 12 in total | None |
| `cooperative` | The same three groups retain their local histories and other candidates | Up to 4 calls per group, 12 in total | Every `--exchange-interval` rounds (default 2), each group simultaneously sends one of its best policies to the next group in the ring A→B, B→C, C→A. No migration follows the final generation round. |

All three modes share the same starting policies. Group A starts with shortest processing time first, B with most work remaining first, and C with random weights from a fixed seed. The `single` agent receives all three. Training evaluations of these initial candidates count toward the total evaluation budget. The model configuration, policy space, evaluator, data, and budget limits are the same across modes. Migration in cooperative mode requires no extra model calls and leaves local candidates in place.

Groups exchange policies only when at least one generation round remains and the evaluation budget has room for more candidates. A migration after the last round could never affect a proposal, so the groups omit it. The default budget allows just four rounds per group. With `--exchange-interval 2`, groups exchange policies once, after round 2. Cooperation can therefore affect at most six evaluations in the final two rounds. To give migration more opportunity to influence the search, use `--exchange-interval 1` or increase `--max-calls`.

**Baselines without model calls**

- `shortest_processing_time` prioritizes the shortest operation. This fixed rule uses the experiment’s candidate set (`--candidate-filter`) and makes no model calls.
- `most_work_remaining` prioritizes jobs with more processing time left. It uses the same configured candidate set and makes no model calls.
- `pruned_shortest_processing_time` and `pruned_most_work_remaining` apply the same two rules with JobShopLib’s default candidate pruning always enabled. Tests verify that their results match JobShopLib’s built-in SPT and MWR rules on every instance. Reports include both textbook baselines regardless of the configured search space.
- `random_search` samples random weights with a fixed seed and the same candidate evaluation limit as the agent methods. Each fixed rule needs only one evaluation of its own policy.
- `cmaes_search` runs CMA-ES on the five weights mapped to the unit hypercube. It uses the default parameters from Hansen’s tutorial and a population of 8. It starts from the shared initial policy with the lowest training mean and keeps that policy’s tie-breaking rule. It has the same evaluation limit as `random_search` and makes no model calls. Five bounded real weights form a fixed, low-dimensional numerical search space in which classical optimizers such as CMA-ES often outperform LLM proposers (see [arXiv:2603.24647](https://arxiv.org/abs/2603.24647)). Compare agent methods against both CMA-ES and random search. The default 15 evaluations cover only about 1.5 generations, so this run gives a conservative baseline for CMA-ES.

**Model control**

- `llm_sampling` uses the same model, budget accounting, and three initial candidates as the agent methods. Each call independently proposes one policy using the same prompt without feedback history. There are no groups, migration, or selection pressure. This is the independent sampling ablation commonly used to evaluate evolutionary LLM search. Omitting history makes each call cheaper. With equal call counts, the agent methods consume more tokens. [arXiv:2610.23977](https://arxiv.org/abs/2610.23977) notes that this difference can overstate the advantage of evolutionary search. Check `Tokens / call` in the report or compare methods with `--budget-unit tokens`. On the mock backend, this control samples from a random distribution of rules and says nothing about a real model’s prior.

### Policy space and determinism

The model must return a JSON object that satisfies the schema. This example implements shortest processing time first.

```json
{
  "weights": {
    "processing_time": 1,
    "remaining_work": 0,
    "remaining_operations": 0,
    "earliest_start": 0,
    "machine_load": 0
  },
  "tie_break": "job_id",
  "candidate_filter": "none"
}
```

All five weights are required. Each must be a finite real number in `[-10, 10]`. The validator rejects unknown fields. The default `tie_break` is `job_id`. The other allowed values are `shortest_processing_time` and `most_work_remaining`.

The experiment fixes `candidate_filter` through `--candidate-filter`. The prompt states the required value. If the model omits the field, the experiment supplies it. Any other value causes the proposal to fail. Older results without this field are read as `none`. The program never runs model-generated Python or uses `exec` or `eval`. The model cannot change the evaluator, data, or constraints.

At each decision, the trusted dispatcher computes these features for the candidate operations.

| Field | Feature |
| --- | --- |
| `processing_time` | Processing time of the current operation |
| `remaining_work` | Total processing time left in the job, including the current operation |
| `remaining_operations` | Number of operations left in the job, including the current one |
| `earliest_start` | The later of the job’s ready time and the machine’s available time |
| `machine_load` | Total processing time of all unscheduled operations assigned to the current machine across all jobs |

The dispatcher divides each feature by its maximum across the current candidates. A zero maximum gives a normalized value of zero. It then computes the weighted sum. **A lower score means higher priority.** Most work remaining first therefore uses `remaining_work = -1`. Ties are resolved first by the selected allowed rule, then by job ID and operation ID. The selected operation starts at the earliest time permitted by job precedence and machine availability. A valid schedule can still be suboptimal.

The candidate set is an experimental condition controlled by `--candidate-filter`.

| Value | Candidate operations |
| --- | --- |
| `none` (default, consistent with earlier versions) | The next unscheduled operation of each job, including operations that can start only in the future. A rule can leave a machine idle to wait for a short operation, so the weight on `earliest_start` matters. |
| `pruned` | JobShopLib’s default `dominated_operations` + `non_immediate_operations` filters. An operation remains eligible only if it can start at the earliest available time and no other candidate on the same machine could finish before it starts. All remaining candidates have the same `earliest_start`, so that weight no longer affects the ranking. |

This choice has a large effect. On the default 6×6 data, pruning reduces the SPT training mean from 238.875 to 123.5. Pruned MWR scores 115.625, beating every mock search method in the unpruned space (see the results below). Keep this condition fixed and report it when comparing search designs.

### Data splits and reference solutions

- **FT06** is a public benchmark loaded through JobShopLib. It serves as a benchmark and a correctness check. The known optimal makespan is 55. Agent prompts never include this target at runtime. The report can mark a valid solution with makespan 55 as a match for the known optimum.
- **Generated training and held-out test sets** contain eight 6×6 instances each by default. Each job visits each machine once in a random order. Processing times are integers drawn uniformly from `1..20`. You can configure the dimensions, instance counts, and maximum processing time.
- **Independent random streams** for training and testing are derived from `--data-seed` (default `2026`) and the split name. Changing the training set size leaves the test set unchanged. The search repeats controlled by `--seeds 7 19` use the same data for paired comparisons. Change `--data-seed` explicitly to draw a new dataset. The code rejects exact duplicates across the two generated splits.
- **OR-Tools CP-SAT** builds a separate constraint model and solves each instance with an explicit time limit and a single solver worker. The program records the status, objective, valid lower bound, and elapsed time. Only `OPTIMAL` proves optimality. With `FEASIBLE` or a timeout, the available evidence is the best feasible solution found, if any, and the lower bound. Neither status establishes the true optimum. The independent validator also checks all solver schedules.

For every candidate and final schedule, the validator checks that each operation appears exactly once, machines and processing times match the input, job precedence holds, and machine intervals do not overlap. It recomputes the makespan from actual finish times. Invalid solutions are rejected and cannot enter the candidate ranking.

## Budgets and real models

Each method has its own budget ledger for each search seed. All groups and concurrent tasks within that method share the ledger. The following limits apply by default.

| Option | Default | Meaning |
| --- | --- | --- |
| `--max-calls` | 12 | Total generation calls per agent method, split equally across the three groups in grouped modes. There is no hard-coded ceiling. If you raise this limit, also raise `--max-evaluations` and `--max-tokens`. |
| `--max-tokens` | 24000 | Combined input and output token budget per method |
| `--max-output-tokens` | 512 | Maximum output tokens per generation |
| `--max-evaluations` | 15 | Maximum number of policy evaluations over the entire training set, including the three initial candidates |
| `--workers` | 1 | Number of CPU workers evaluating candidates |
| `--solver-time-limit` | 2 | Seconds allowed per instance for the CP-SAT reference solve |
| `--candidate-filter` | `none` | Candidate set for the search space, either `none` or `pruned` (see “Policy space and determinism”). This setting leaves the `pruned_*` baselines unchanged. |
| `--exchange-interval` | 2 | Rounds between migrations in cooperative mode. No migration follows the final round. |
| `--budget-unit` | `calls` | Under `calls`, the original protocol splits `--max-calls` equally across groups. Under `tokens`, there are no per-group call quotas. All model-based methods use round-robin calls until the remaining shared token budget cannot cover the next reservation. This lets methods with different prompt lengths compete on equal token budgets. When using `tokens`, set `--max-calls` and `--max-evaluations` high enough for `--max-tokens` to be the binding limit. The `stop_reason` field identifies the limit that ended the search. |

Failed calls, invalid JSON responses, and retries all consume the generation budget. There are no hidden retries. The ledger reserves a conservative token allowance before sending a request and records available usage figures after the response. Results distinguish provider-reported counts from local estimates and missing measurements. Missing values never count as zero.

Results also include call counts, failures, candidate evaluations, individual instance schedules, wall-clock time, and CPU time. Budgets are upper bounds. A method can stop short because of model failures or insufficient tokens. Compare actual usage when reading the results.

### Configure an OpenAI-compatible endpoint

The repository originally had no model client, so it includes a configurable `/chat/completions` client. Supply credentials securely through the `SWARM_API_KEY` environment variable. Keep keys out of command arguments, repository files, and result files. Set `SWARM_MODEL` to a model ID your provider supports. Optionally set `SWARM_BASE_URL` to the compatible service’s HTTPS API root (default `https://api.openai.com/v1`). Keep credentials and query parameters out of the URL.

After setting these variables securely in your environment, run the following command.

```bash
.venv/bin/swarm-scheduler-lab run \
  --backend real --methods all --seeds 7 \
  --model "$SWARM_MODEL" \
  --base-url "${SWARM_BASE_URL:-https://api.openai.com/v1}" \
  --max-calls 12 --max-tokens 24000 --max-output-tokens 512 \
  --max-evaluations 15 --workers 1 --solver-time-limit 2 \
  --output results/real
```

The three agent methods and `llm_sampling` together make at most **48 generation calls** for this command. The non-model baselines make no API calls. Each additional seed gets a fresh set of budgets. Automatic retries are off by default. Any retries must count against the same hard budget. Once the compatible service is reachable, start with a small comparison using real models before increasing the budget. Keep mock and real-model statistics separate.

The environment used for this release had no explicitly configured model API key, model ID, or compatible endpoint. **No real-model experiments were run.** The real backend is implemented, but experimental validation still requires real model runs. The mock results in the report cannot establish real-model performance.

## Outputs and reproducibility

The output directory contains the following files for inspection.

| File | Contents |
| --- | --- |
| `results.json` | Run configuration, actual data instances, training feedback for each candidate, best policies, final schedules, solver references, and resource usage |
| `summary.csv` | Makespan, schedule validity rate, mean gap to the CP-SAT lower bound, and resource summary for each method, seed, and data split |
| `evaluations.csv` | Search trajectory indexed by cumulative candidate evaluations |
| `convergence.png` | Best mean training makespan against cumulative candidate evaluations |
| `tokens.png` | Best training result against cumulative tokens for real-model runs with available usage data. The plot identifies how usage was measured. |
| `gantt.png` | A Gantt chart of a representative schedule produced by the best policy of the method chosen by training score |
| `report.md` | Experiment report distinguishing mock and real runs, training, test, and FT06 results, and the differences between a current solution, a known reference, and a solver proof |

To reproduce a run, use the same lock file, Python version, command arguments, seeds, and backend. A given seed reproduces the mock candidates, training feedback, and final schedules. Wall-clock and CPU time vary with machine load. Near the time limit, the environment can also affect CP-SAT’s final status. A real model’s output can vary with service versions or sampling. Even a supplied seed cannot guarantee bit-for-bit reproducibility.

Start with the backend label and actual resource usage in `report.md`. Then examine the training search curves, held-out performance, and FT06 results. Mean makespan gives longer instances more influence. The `mean_gap_to_lower_bound` metric gives every instance equal weight by computing (makespan − lower bound) / lower bound per instance and averaging those ratios. Since it uses a valid CP-SAT lower bound, it provides an upper bound on the true optimality gap. It equals the true gap only when `gap_bounds_proven_optimal` equals the number of valid instances. If any valid schedule lacks a usable lower bound, the column stays blank to avoid reporting a partial mean.

Reserve the held-out set for final evaluation. Repeatedly tuning parameters on its results invalidates any claim that the test set remains untouched. Multiple search seeds provide independent repetitions, but a two-seed demonstration cannot establish statistical significance or general superiority.

## Recorded validation results

The validation below and the `examples/mock-demo/` example predate the addition of `--candidate-filter`, `--exchange-interval`, and the `pruned_*` baselines. With the default `--candidate-filter none`, a candidate-by-candidate comparison using the same command confirmed that the six original methods produced unchanged candidates, scores, and schedules. The only difference is that cooperative mode no longer records an ineffective migration after round 4.

This validation run installed the locked dependencies, ran the full `pytest` suite (**59 passed**), ran the offline `smoke` check, ran all methods in the default 6×6 experiment with two search seeds, tested a run with two CPU workers, and rebuilt the report from saved JSON. A separate clean virtual environment also passed the smoke check after installation from the full lock file. Both smoke runs produced identical policies, scores, and schedules. Both `pip check` and `git diff --check` passed.

The default experiment used data seed 2026, eight training instances, and eight held-out instances. These results are a **mock demonstration of the pipeline**. For each search seed, each agent method used 12 simulated generations and 15 candidate evaluations. Random search also evaluated 15 candidates. Each fixed rule needed one evaluation. Across both seeds, the agent methods made 72 **mock** calls and no real model calls. All candidate and final schedules were valid (100%).

| Method | Seed 7 training mean | Seed 7 held-out mean | Seed 19 training mean | Seed 19 held-out mean | FT06 (7 / 19) |
| --- | --- | --- | --- | --- | --- |
| single | 120.500 | 120.000 | 128.125 | 123.250 | 60 / 69 |
| independent | 120.000 | 120.250 | 126.000 | 122.875 | 61 / 58 |
| cooperative | 120.000 | 120.250 | 126.000 | 122.875 | 61 / 58 |
| shortest_processing_time | 238.875 | 221.500 | 238.875 | 221.500 | 109 / 109 |
| most_work_remaining | 140.500 | 135.750 | 140.500 | 135.750 | 74 / 74 |
| random_search | 122.750 | 117.875 | 119.875 | 120.625 | 61 / 61 |

In that run, CP-SAT returned `OPTIMAL` for all 16 generated instances and FT06. The FT06 objective and lower bound were both 55. The best FT06 score among the search methods was 58, so **none matched the known optimum**. For both mock seeds, independent and cooperative search produced identical results. Random search had a lower held-out mean than either. These numbers provide no evidence of a cooperation advantage for real LLMs.

After adding the pruned baselines and rerunning the same command with the **mock** backend, both seeds gave identical results for those baselines. For `pruned_shortest_processing_time`, the training mean was 123.5, the held-out mean was 126.625, and FT06 scored 88. For `pruned_most_work_remaining`, the corresponding values were 115.625, 114.25, and 61. Without any search, pruned MWR beat the training means of all methods in the table above. With `--candidate-filter pruned`, the search methods achieved training means of 114.125–115.375, close to pruned MWR’s 115.625. In this small experiment, pruning left little room for search to improve the result. Larger instances or budgets are needed to distinguish the search designs.

After adding `llm_sampling` and `cmaes_search`, a record-by-record comparison of `results.json` from the same command before and after the change confirmed that the original methods produced identical candidates, scores, migrations, and token counts. With the same default **mock** command, the results for seeds 7 and 19 were as follows.

- `cmaes_search` had training means of 118.25 / 122.125, held-out means of 116.75 / 125.875, and FT06 scores of 56 / 61.
- `llm_sampling` had training means of 140.5 / 139.375 and held-out means of 135.75 / 145.75.

Estimated tokens per call were about 358 for `single`, 330–335 for `independent` and `cooperative`, and 263 for `llm_sampling`. At 12 calls each, the agent methods used about 25–35% more tokens. With `--budget-unit tokens --max-tokens 24000 --max-calls 1000 --max-evaluations 1003`, `single`, `independent`, and `cooperative` each made around 61–63 calls, while `llm_sampling` made 86. Mock sampling produces random rules. These figures illustrate the accounting and execution flow and cannot determine which search design works better with real models.

The raw example data, report, and plots are available in [`examples/mock-demo/`](examples/mock-demo/). The metadata records the source hash and the working tree state at runtime. Timings reflect the actual run and can vary across machines. **No real-model experiments were run.** The compatible client’s usage accounting, failure handling, and redirect behavior were tested with synthetic local responses.

## Implementation

`src/swarm_scheduler_lab/` contains instance generation, schema-constrained policies, JobShopLib dispatching, independent validation, the CP-SAT reference model, budget accounting, model backends, the three search modes, the independent sampling control, the CMA-ES baseline (`cmaes.py`), the CLI, and report generation. The `tests/` suite covers constraint violations, determinism, budget failures and concurrency, migration between groups, training and test isolation, mock reproducibility, and an end-to-end smoke test. The project requires no extra Git worktree. The cloud task already used an isolated checkout.

## Limitations and further validation

The first version searches only linear dispatching rules over five features and a small set of tie-breaking rules. It does not discover arbitrary programs, train models, make online decisions for individual actions, or guarantee a globally optimal result. Small random instances and FT06 cannot represent every industrial scheduling distribution. The short default CP-SAT time limit can leave some instances without a proof of optimality. Retain both bounds and the solver status.

Determining whether real models beat random search, CMA-ES, and independent sampling, and whether cooperation beats independent search, requires a fixed experimental protocol, enough repetitions, and measured resource use. [arXiv:2609.19799](https://arxiv.org/abs/2609.19799) reports that rankings change with the number of seeds and iteration depth. A comparison at a single budget level is insufficient to draw a conclusion.

## Sources and license

This project implements the scheduling experiment independently using library APIs. The interfaces were checked against the installed versions of JobShopLib 1.7.2 and OR-Tools 9.12.4544. The following primary sources informed the implementation.

- [JobShopLib source and project](https://github.com/Pabloo22/job_shop_lib)
- [JobShopLib Dispatching Rules documentation](https://job-shop-lib.readthedocs.io/en/stable/examples/03-Dispatching-Rules.html) (the project also stores the official example notebook at `docs/source/examples/03-Dispatching-Rules.ipynb`)
- [Google OR-Tools guide to job shop scheduling](https://developers.google.com/optimization/scheduling/job_shop)
- [Official minimal OR-Tools job shop example](https://github.com/google/or-tools/blob/stable/ortools/sat/samples/minimal_jobshop_sat.py)

The project code is available under the [MIT License](LICENSE). See [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) for JobShopLib’s MIT notice, the source of its bundled FT06 data, and attribution for OR-Tools under Apache-2.0.
