# B8: page-grounded questions (2026-11-21)

**Script:** `bench/b8_page.py`. **Data:** `bench/data/page_questions.json`.
- 4 fictional pages: a contest, a programming problem, a product and a news article, sent as Page Model v2 snapshots.
- 33 questions: 13 direct, 11 deictic ("contest này…", "how much is this?") and 9 not answerable from the page.
- The total cost was **$0.053**, against a cap of $0.30.

Grading:
- It is mechanical: every fact group must appear in the answer.
- An unanswerable question counts as correct only when the agent abstains.
- Referent accuracy applies to deictic questions only. It checks that the resolved referent or the standalone query names the page entity.

## Results

| method | model | accuracy | answerable | abstain on unanswerable | referent | cited answers | LLM calls / q | $ / q | p50 s |
|---|---|---|---|---|---|---|---|---|---|
| page-blind (today's embedded path, no KB) | deepseek-v4.1-flash | 9/33 = 27% | 0% | 100% | — | — | 1.0 | 0.00006 | 0.8 |
| page-dump (whole page in one prompt) | deepseek-v4.1-flash | 33/33 = 100% | 100% | 100% | — | 0% | 1.0 | 0.00006 | 0.8 |
| ours-noplan (PR5′ without answer_plan) | deepseek-v4.1-flash | 33/33 = 100% | 100% | 100% | — | 100% | 2.0 | 0.00026 | 2.1 |
| **ours** (PR5′) | deepseek-v4.1-flash | **33/33 = 100%** | 100% | 100% | **11/11** | 100% | 2.0 | 0.00027 | 2.2 |
| ours | qwen3.6-flash | 33/33 = 100% | 100% | 100% | 10/11 | 100% | 1.9 | 0.00056 | 2.6 |
| ours | glm-5.3-flash | 32/33 = 97% | 96% | 100% | 10/11 | 100% | 1.7 | 0.00038 | 4.6 |

Paired McNemar tests on deepseek:
- ours vs page-blind: 24 items only ours got right, 0 the other way, p = 1e-7.
- ours vs page-dump: no difference.
- ours vs ours-noplan: no difference.

## What this shows

1. **Seeing the page is what matters.** Without page text the agent cannot answer anything about the page: answerable accuracy was 0%. The "100% abstain" score for that method is trivial, because it abstains on everything.
2. **On short, clean pages the planner adds no accuracy.** Pasting the page into one prompt scored as well as ours, at about a quarter of the cost and latency. This is an honest null result for the planner's *accuracy* on this set.
3. **What ours adds is not measured by accuracy.**
   - Every answer carries verifiable evidence ids. Page-dump has no citations.
   - Deictic referents are resolved explicitly: 11/11 on deepseek. That is what drives KB retrieval and `ui_read` on a linked page, and this single-page set does not exercise either.
   - Page text stays inside the nonce fence.
   - An answer with no evidence is abstained in code.
4. **Misses.**
   - **glm-5.3-flash p1:** the classify call returned an empty completion (a reasoning model running out of the token cap). It fell back to outlier and replied "didn't understand". Ten classify calls hit empty or invalid JSON in this sweep, and the rest recovered on retry.
   - **qwen a2:** the referent was given in English ("Ben Thanh University's opening ceremony"). This is a grader-strictness miss, not a wrong answer.

## Gaps the set does not yet cover

Next time, to separate ours from page-dump, add:
- long pages beyond the 12-section / 2000-character cap, where query-biased section selection matters;
- prompt injection inside page text;
- multi-turn referents ("còn bài kia thì sao?");
- questions whose answer is on a linked page (`ui_read`) or in the KB.
