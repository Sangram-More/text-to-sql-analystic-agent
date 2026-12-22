# Eval report: bird with ollama/qwen2.5-coder:7b

Run `eval-20261222-114222-58905d+eval-20261222-134138-74d203`, 2026-12-22T14:14:24. Hints on.

| Metric | Value |
|---|---|
| Questions scored | 50 (skipped 0 with failing trusted SQL) |
| **Execution accuracy** | **80.0%** |
| Total cost | $0.0000 |
| Cost per query (avg / p95) | $0.00000 / $0.00000 |
| Latency (avg / p95) | 125.18s / 442.23s |
| Tokens in / out | 206,418 / 3,173 |
| Avg attempts per question | 1.12 |

## By difficulty

| Difficulty | Questions | Accuracy |
|---|---:|---:|
| challenging | 5 | 60.0% |
| moderate | 11 | 72.7% |
| simple | 34 | 85.3% |

## By database

| Database | Questions | Accuracy |
|---|---:|---:|
| california_schools | 6 | 66.7% |
| card_games | 7 | 85.7% |
| codebase_community | 6 | 83.3% |
| debit_card_specializing | 3 | 100.0% |
| european_football_2 | 2 | 50.0% |
| financial | 3 | 66.7% |
| formula_1 | 4 | 100.0% |
| student_club | 5 | 80.0% |
| superhero | 2 | 100.0% |
| thrombosis_prediction | 6 | 66.7% |
| toxicology | 6 | 83.3% |

## Failure types

| Failure | Count |
|---|---:|
| wrong_result | 7 |
| schema_error | 2 |
| llm_error | 1 |

## First failures

**bird-51** (california_schools, simple, wrong_result): In which mailing street address can you find the school that has the lowest average score in reading? Also give the school's name.

- Agent SQL: `SELECT T2.MailStreet, T1.sname AS `School Name` FROM satscores AS T1 INNER JOIN schools AS T2 ON T1.cds = T2.CDSCode ORDER BY T1.AvgScrRead ASC LIMIT 1`
- Trusted SQL: `SELECT T2.MailStreet, T2.School FROM satscores AS T1 INNER JOIN schools AS T2 ON T1.cds = T2.CDSCode WHERE T1.AvgScrRead IS NOT NULL ORDER BY T1.AvgScrRead ASC LIMIT 1`

**bird-65** (california_schools, moderate, wrong_result): What is the ratio in percentage of Santa Clara County schools that are locally funded compared to all other types of charter school funding?

- Agent SQL: `SELECT CAST(SUM(CASE WHEN T2.FundingType = 'Locally funded' THEN 1 ELSE 0 END) AS REAL) * 100 / COUNT(*) FROM frpm AS T1 INNER JOIN schools AS T2 ON T1.CDSCode = T2.CDSCode WHERE T2.County = 'Santa Clara' LIMIT 100001`
- Trusted SQL: `SELECT CAST(SUM(CASE WHEN FundingType = 'Locally funded' THEN 1 ELSE 0 END) AS REAL) * 100 / SUM(CASE WHEN FundingType != 'Locally funded' THEN 1 ELSE 0 END) FROM schools WHERE County = 'Santa Clara' AND Charter = 1`

**bird-440** (card_games, simple, wrong_result): Which foreign language used by "A Pedra Fellwar"?

- Agent SQL: `SELECT T2.language FROM cards AS T1 INNER JOIN foreign_data AS T2 ON T1.uuid = T2.uuid WHERE T1.name = 'A Pedra Fellwar' LIMIT 100001`
- Trusted SQL: `SELECT DISTINCT language FROM foreign_data WHERE name = 'A Pedra Fellwar'`

**bird-689** (codebase_community, simple, wrong_result): Identify the display name and location of the user, who was the last to edit the post with ID 183.

- Agent SQL: `SELECT T1.DisplayName, T1.Location FROM users AS T1 INNER JOIN posts AS T2 ON T1.Id = T2.LastEditorUserId WHERE T2.Id = 183 ORDER BY T2.LastEditDate DESC LIMIT 1`
- Trusted SQL: `SELECT T2.DisplayName, T2.Location FROM posts AS T1 INNER JOIN users AS T2 ON T1.OwnerUserId = T2.Id WHERE T1.Id = 183 ORDER BY T1.LastEditDate DESC LIMIT 1`

**bird-1034** (european_football_2, simple, llm_error): List the players' api id who had the highest above average overall ratings in 2010.

- Agent SQL: `-`
- Trusted SQL: `SELECT player_api_id FROM Player_Attributes WHERE SUBSTR(`date`, 1, 4) = '2010' ORDER BY overall_rating DESC LIMIT 1`
- Error: Could not reach Ollama at http://localhost:11434. Is it running? (timed out)

**bird-189** (financial, moderate, wrong_result): Name the account numbers of female clients who are oldest and have lowest average salary?

- Agent SQL: `SELECT T1.account_id FROM account AS T1 INNER JOIN district AS T2 ON T1.district_id = T2.district_id INNER JOIN disp AS T3 ON T1.account_id = T3.account_id INNER JOIN client AS T4 ON T3.client_id = T4.client_id WHERE T2.district_id = ( SELECT district_id FROM client WHERE gender = 'F' ORDER BY birth_date ASC LIMIT 1 ) ORDER BY T2.A11 DESC LIMIT 1`
- Trusted SQL: `SELECT T3.account_id FROM client AS T1 INNER JOIN district AS T2 ON T1.district_id = T2.district_id INNER JOIN account AS T3 ON T2.district_id = T3.district_id INNER JOIN disp AS T4 ON T1.client_id = T4.client_id AND T4.account_id = T3.account_id  WHERE T1.gender = 'F' ORDER BY T1.birth_date ASC, T2.A11 ASC LIMIT 1`

**bird-1436** (student_club, simple, schema_error): Please provide links to events for members who have paid more than 50 dollar.

- Agent SQL: `SELECT T1.link_to_event FROM expense AS T1 WHERE T1.cost > 50`
- Trusted SQL: `SELECT DISTINCT T3.link_to_event FROM expense AS T1 INNER JOIN member AS T2 ON T1.link_to_member = T2.member_id INNER JOIN attendance AS T3 ON T2.member_id = T3.link_to_member WHERE T1.cost > 50`
- Error: no such column: T1.link_to_event

**bird-1149** (thrombosis_prediction, moderate, wrong_result): Are there more in-patient or outpatient who were male? What is the deviation in percentage?

- Agent SQL: `SELECT    CASE      WHEN SUM(CASE WHEN Admission = '+' THEN 1 ELSE 0 END) > SUM(CASE WHEN Admission = '-' THEN 1 ELSE 0 END) THEN 'In-patient'     ELSE 'Outpatient'   END AS Gender,   ABS(SUM(CASE WHEN Admission = '+' THEN 1 ELSE 0 END) - SUM(CASE WHEN Admission = '-' THEN 1 ELSE 0 END)) * 100.0 /    (SUM(CASE WHEN Admission = '+' THEN 1 ELSE 0 END) + SUM(CASE WHEN Admission = '-' THEN 1 ELSE 0 EN`
- Trusted SQL: `SELECT CAST(SUM(CASE WHEN Admission = '+' THEN 1 ELSE 0 END) AS REAL) * 100 / SUM(CASE WHEN Admission = '-' THEN 1 ELSE 0 END) FROM Patient WHERE SEX = 'M'`

**bird-1236** (thrombosis_prediction, challenging, wrong_result): For all the female patient age 50 and above, who has abnormal red blood cell count. State if they were admitted to hospital.

- Agent SQL: `SELECT DISTINCT T1.ID, T1.SEX, T1.Birthday, T1.Admission FROM Patient AS T1 INNER JOIN Laboratory AS T2 ON T1.ID = T2.ID WHERE T1.SEX = 'F' AND STRFTIME('%Y', CURRENT_TIMESTAMP) - STRFTIME('%Y', T1.Birthday) >= 50 AND (T2.RBC <= 3.5 OR T2.RBC >= 6.0) LIMIT 100001`
- Trusted SQL: `SELECT DISTINCT T1.ID, T1.Admission FROM Patient AS T1 INNER JOIN Laboratory AS T2 ON T1.ID = T2.ID WHERE T1.SEX = 'F' AND (T2.RBC <= 3.5 OR T2.RBC >= 6.0) AND STRFTIME('%Y', CURRENT_TIMESTAMP) - STRFTIME('%Y', T1.Birthday) >= 50`

**bird-198** (toxicology, challenging, schema_error): On average how many carcinogenic molecules are single bonded?

- Agent SQL: `SELECT CAST(SUM(CASE WHEN T1.bond_type = '-' THEN 1 ELSE 0 END) AS REAL) / COUNT(T1.atom_id) AS average_single_bonded_carcinogenic_molecules FROM atom AS T1 INNER JOIN connected AS T2 ON T1.atom_id = T2.atom_id INNER JOIN molecule AS T3 ON T1.molecule_id = T3.molecule_id WHERE T3.label = '+'`
- Trusted SQL: `SELECT AVG(single_bond_count) FROM (SELECT T3.molecule_id, COUNT(T1.bond_type) AS single_bond_count FROM bond AS T1  INNER JOIN atom AS T2 ON T1.molecule_id = T2.molecule_id INNER JOIN molecule AS T3 ON T3.molecule_id = T2.molecule_id WHERE T1.bond_type = '-' AND T3.label = '+' GROUP BY T3.molecule_id) AS subquery`
- Error: no such column: T1.bond_type
