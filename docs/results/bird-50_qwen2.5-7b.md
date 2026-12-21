# Eval report: bird with ollama/qwen2.5:7b

Run `eval-20261221-131010-e49249`, 2026-12-21T15:11:48. Hints on.

| Metric | Value |
|---|---|
| Questions scored | 50 (skipped 0 with failing trusted SQL) |
| **Execution accuracy** | **60.0%** |
| Total cost | $0.0000 |
| Cost per query (avg / p95) | $0.00000 / $0.00000 |
| Latency (avg / p95) | 145.54s / 601.81s |
| Tokens in / out | 187,828 / 2,905 |
| Avg attempts per question | 1.04 |

## By difficulty

| Difficulty | Questions | Accuracy |
|---|---:|---:|
| challenging | 5 | 20.0% |
| moderate | 11 | 63.6% |
| simple | 34 | 64.7% |

## By database

| Database | Questions | Accuracy |
|---|---:|---:|
| california_schools | 6 | 50.0% |
| card_games | 7 | 28.6% |
| codebase_community | 6 | 50.0% |
| debit_card_specializing | 3 | 100.0% |
| european_football_2 | 2 | 50.0% |
| financial | 3 | 66.7% |
| formula_1 | 4 | 100.0% |
| student_club | 5 | 80.0% |
| superhero | 2 | 100.0% |
| thrombosis_prediction | 6 | 50.0% |
| toxicology | 6 | 50.0% |

## Failure types

| Failure | Count |
|---|---:|
| wrong_result | 16 |
| llm_error | 3 |
| schema_error | 1 |

## First failures

**bird-1034** (european_football_2, simple, llm_error): List the players' api id who had the highest above average overall ratings in 2010.

- Agent SQL: `-`
- Trusted SQL: `SELECT player_api_id FROM Player_Attributes WHERE SUBSTR(`date`, 1, 4) = '2010' ORDER BY overall_rating DESC LIMIT 1`
- Error: Could not reach Ollama at http://localhost:11434. Is it running? (timed out)

**bird-1149** (thrombosis_prediction, moderate, wrong_result): Are there more in-patient or outpatient who were male? What is the deviation in percentage?

- Agent SQL: `SELECT      CASE          WHEN SUM(CASE WHEN Admission = '+' THEN 1 ELSE 0 END) > SUM(CASE WHEN Admission = '-' THEN 1 ELSE 0 END) THEN 'In-patient'         ELSE 'Out-patient'     END AS Admission_Type,     (SUM(CASE WHEN Admission = '+' THEN 1 ELSE 0 END) - SUM(CASE WHEN Admission = '-' THEN 1 ELSE 0 END)) * 100.0 / SUM(CASE WHEN SEX = 'M' THEN 1 ELSE 0 END) AS Percentage_Deviation FROM      Pati`
- Trusted SQL: `SELECT CAST(SUM(CASE WHEN Admission = '+' THEN 1 ELSE 0 END) AS REAL) * 100 / SUM(CASE WHEN Admission = '-' THEN 1 ELSE 0 END) FROM Patient WHERE SEX = 'M'`

**bird-1232** (thrombosis_prediction, challenging, wrong_result): Provide ID, sex and age of patient who has blood glucose (GLU) not within normal range but with total cholesterol(T-CHO) within normal range.

- Agent SQL: `SELECT T1.ID, T1.SEX, JULIANDAY('now') - JULIANDAY(T1.Birthday) / 365 AS Age  FROM Patient AS T1  INNER JOIN Laboratory AS T2 ON T1.ID = T2.ID  WHERE T2.GLU >= 180 AND T2.`T-CHO` < 250 LIMIT 100001`
- Trusted SQL: `SELECT DISTINCT T1.ID, T1.SEX , STRFTIME('%Y', CURRENT_TIMESTAMP) - STRFTIME('%Y', T1.Birthday) FROM Patient AS T1 INNER JOIN Laboratory AS T2 ON T1.ID = T2.ID WHERE T2.GLU >= 180 AND T2.`T-CHO` < 250`

**bird-1236** (thrombosis_prediction, challenging, wrong_result): For all the female patient age 50 and above, who has abnormal red blood cell count. State if they were admitted to hospital.

- Agent SQL: `SELECT T1.ID, T1.SEX, T1.Birthday, T1.Admission FROM Patient AS T1 INNER JOIN Laboratory AS T2 ON T1.ID = T2.ID WHERE T1.SEX = 'F' AND STRFTIME('%Y', CURRENT_TIMESTAMP) - STRFTIME('%Y', T1.Birthday) >= 50 AND (T2.RBC <= 3.5 OR T2.RBC >= 6.0) LIMIT 100001`
- Trusted SQL: `SELECT DISTINCT T1.ID, T1.Admission FROM Patient AS T1 INNER JOIN Laboratory AS T2 ON T1.ID = T2.ID WHERE T1.SEX = 'F' AND (T2.RBC <= 3.5 OR T2.RBC >= 6.0) AND STRFTIME('%Y', CURRENT_TIMESTAMP) - STRFTIME('%Y', T1.Birthday) >= 50`

**bird-13** (california_schools, simple, llm_error): Please list the phone numbers of the schools with the top 3 SAT excellence rate.

- Agent SQL: `-`
- Trusted SQL: `SELECT T1.Phone FROM schools AS T1 INNER JOIN satscores AS T2 ON T1.CDSCode = T2.cds ORDER BY CAST(T2.NumGE1500 AS REAL) / T2.NumTstTakr DESC LIMIT 3`
- Error: Could not reach Ollama at http://localhost:11434. Is it running? (timed out)

**bird-1436** (student_club, simple, schema_error): Please provide links to events for members who have paid more than 50 dollar.

- Agent SQL: `SELECT DISTINCT link_to_event FROM expense WHERE cost > 50`
- Trusted SQL: `SELECT DISTINCT T3.link_to_event FROM expense AS T1 INNER JOIN member AS T2 ON T1.link_to_member = T2.member_id INNER JOIN attendance AS T3 ON T2.member_id = T3.link_to_member WHERE T1.cost > 50`
- Error: no such column: link_to_event

**bird-189** (financial, moderate, wrong_result): Name the account numbers of female clients who are oldest and have lowest average salary?

- Agent SQL: `SELECT T1.account_id FROM account AS T1 INNER JOIN disp AS T2 ON T1.account_id = T2.account_id INNER JOIN client AS T3 ON T2.client_id = T3.client_id INNER JOIN district AS T4 ON T3.district_id = T4.district_id WHERE T3.gender = 'F' AND T3.district_id = ( SELECT district_id FROM client WHERE gender = 'F' ORDER BY birth_date ASC LIMIT 1 ) ORDER BY T4.A11 ASC LIMIT 1`
- Trusted SQL: `SELECT T3.account_id FROM client AS T1 INNER JOIN district AS T2 ON T1.district_id = T2.district_id INNER JOIN account AS T3 ON T2.district_id = T3.district_id INNER JOIN disp AS T4 ON T1.client_id = T4.client_id AND T4.account_id = T3.account_id  WHERE T1.gender = 'F' ORDER BY T1.birth_date ASC, T2.A11 ASC LIMIT 1`

**bird-198** (toxicology, challenging, wrong_result): On average how many carcinogenic molecules are single bonded?

- Agent SQL: `SELECT SUM(CASE WHEN T2.bond_type = '-' THEN 1 ELSE 0 END) / COUNT(T1.molecule_id) AS avg_single_bonded FROM molecule AS T1 INNER JOIN bond AS T2 ON T1.molecule_id = T2.molecule_id WHERE T1.label = '+' LIMIT 100001`
- Trusted SQL: `SELECT AVG(single_bond_count) FROM (SELECT T3.molecule_id, COUNT(T1.bond_type) AS single_bond_count FROM bond AS T1  INNER JOIN atom AS T2 ON T1.molecule_id = T2.molecule_id INNER JOIN molecule AS T3 ON T3.molecule_id = T2.molecule_id WHERE T1.bond_type = '-' AND T3.label = '+' GROUP BY T3.molecule_id) AS subquery`

**bird-285** (toxicology, challenging, wrong_result): Name chemical elements that form a bond TR001_10_11.

- Agent SQL: `SELECT T3.element AS atom1_element, T4.element AS atom2_element  FROM bond AS T1  INNER JOIN connected AS T2 ON T1.bond_id = T2.bond_id  INNER JOIN atom AS T3 ON T2.atom_id = T3.atom_id  INNER JOIN atom AS T4 ON T2.atom_id2 = T4.atom_id  WHERE T1.bond_id = 'TR001_10_11' LIMIT 100001`
- Trusted SQL: `SELECT T1.element FROM atom AS T1 INNER JOIN connected AS T2 ON T1.atom_id = T2.atom_id INNER JOIN bond AS T3 ON T2.bond_id = T3.bond_id WHERE T3.bond_id = 'TR001_10_11'`

**bird-326** (toxicology, simple, wrong_result): Which molecule consisted of Sulphur atom with double bond?

- Agent SQL: `SELECT T3.molecule_id FROM atom AS T1 INNER JOIN connected AS T2 ON T1.atom_id = T2.atom_id INNER JOIN bond AS T3 ON T2.bond_id = T3.bond_id WHERE T1.element = 's' AND T3.bond_type = '=' LIMIT 100001`
- Trusted SQL: `SELECT DISTINCT T1.molecule_id FROM atom AS T1 INNER JOIN bond AS T2 ON T1.molecule_id = T2.molecule_id WHERE T1.element = 's' AND T2.bond_type = '='`

**bird-407** (card_games, moderate, llm_error): Lists all types of cards in German.

- Agent SQL: `-`
- Trusted SQL: `SELECT T1.subtypes, T1.supertypes FROM cards AS T1 INNER JOIN foreign_data AS T2 ON T1.uuid = T2.uuid WHERE T2.language = 'German' AND T1.subtypes IS NOT NULL AND T1.supertypes IS NOT NULL`
- Error: Could not reach Ollama at http://localhost:11434. Is it running? (timed out)

**bird-440** (card_games, simple, wrong_result): Which foreign language used by "A Pedra Fellwar"?

- Agent SQL: `SELECT T3.language FROM cards AS T1 INNER JOIN foreign_data AS T2 ON T1.uuid = T2.uuid INNER JOIN set_translations AS T3 ON T1.setCode = T3.setCode WHERE T1.name = 'Fellwar Stone' AND T2.name = 'A Pedra Fellwar' LIMIT 100001`
- Trusted SQL: `SELECT DISTINCT language FROM foreign_data WHERE name = 'A Pedra Fellwar'`

**bird-447** (card_games, simple, wrong_result): Give the code of sets have expansion commander type?

- Agent SQL: `SELECT code FROM sets WHERE type = 'commander' LIMIT 100001`
- Trusted SQL: `SELECT T2.setCode FROM sets AS T1 INNER JOIN set_translations AS T2 ON T2.setCode = T1.code WHERE T1.type = 'commander'`

**bird-451** (card_games, simple, wrong_result): How many cards available in paper have a positive starting maximum hand size?

- Agent SQL: `SELECT COUNT(id) FROM cards WHERE availability LIKE '%paper%' AND hand > 0 LIMIT 100001`
- Trusted SQL: `SELECT SUM(CASE WHEN availability = 'paper' AND hAND = '3' THEN 1 ELSE 0 END) FROM cards`

**bird-457** (card_games, simple, wrong_result): Please list the websites where I can purchase the cards that have the promotional type of "bundle".

- Agent SQL: `SELECT name, purchaseUrls FROM cards WHERE promoTypes = 'bundle' LIMIT 100001`
- Trusted SQL: `SELECT DISTINCT purchaseUrls FROM cards WHERE promoTypes = 'bundle'`

**bird-51** (california_schools, simple, wrong_result): In which mailing street address can you find the school that has the lowest average score in reading? Also give the school's name.

- Agent SQL: `SELECT T2.MailStreet, T2.School FROM satscores AS T1 INNER JOIN schools AS T2 ON T1.cds = T2.CDSCode ORDER BY T1.AvgScrRead ASC LIMIT 1`
- Trusted SQL: `SELECT T2.MailStreet, T2.School FROM satscores AS T1 INNER JOIN schools AS T2 ON T1.cds = T2.CDSCode WHERE T1.AvgScrRead IS NOT NULL ORDER BY T1.AvgScrRead ASC LIMIT 1`

**bird-541** (codebase_community, simple, wrong_result): What is the display name of the user who is the owner of the most valuable post?

- Agent SQL: `SELECT T1.DisplayName FROM users AS T1 INNER JOIN posts AS T2 ON T1.Id = T2.OwnerUserId WHERE T2.Id = ( SELECT PostId FROM votes AS T3 INNER JOIN posts AS T4 ON T3.PostId = T4.Id WHERE T3.UserId = 1465 ORDER BY T4.FavoriteCount DESC LIMIT 1 ) LIMIT 100001`
- Trusted SQL: `SELECT T2.DisplayName FROM posts AS T1 INNER JOIN users AS T2 ON T1.OwnerUserId = T2.Id ORDER BY T1.FavoriteCount DESC LIMIT 1`

**bird-65** (california_schools, moderate, wrong_result): What is the ratio in percentage of Santa Clara County schools that are locally funded compared to all other types of charter school funding?

- Agent SQL: `SELECT      CAST(SUM(CASE WHEN T2.FundingType = 'Locally funded' THEN 1 ELSE 0 END) AS REAL) * 100 / COUNT(*)  FROM      frpm AS T1  INNER JOIN      schools AS T2 ON T1.CDSCode = T2.CDSCode  WHERE      T2.County = 'Santa Clara' LIMIT 100001`
- Trusted SQL: `SELECT CAST(SUM(CASE WHEN FundingType = 'Locally funded' THEN 1 ELSE 0 END) AS REAL) * 100 / SUM(CASE WHEN FundingType != 'Locally funded' THEN 1 ELSE 0 END) FROM schools WHERE County = 'Santa Clara' AND Charter = 1`

**bird-689** (codebase_community, simple, wrong_result): Identify the display name and location of the user, who was the last to edit the post with ID 183.

- Agent SQL: `SELECT T1.DisplayName, T1.Location FROM users AS T1 INNER JOIN posts AS T2 ON T1.Id = T2.LastEditorUserId WHERE T2.Id = 183 LIMIT 100001`
- Trusted SQL: `SELECT T2.DisplayName, T2.Location FROM posts AS T1 INNER JOIN users AS T2 ON T1.OwnerUserId = T2.Id WHERE T1.Id = 183 ORDER BY T1.LastEditDate DESC LIMIT 1`

**bird-696** (codebase_community, simple, wrong_result): Count the number of posts with a tag specified as 'careers'.

- Agent SQL: `SELECT COUNT(*) FROM posts WHERE Tags LIKE '%<careers>%' LIMIT 100001`
- Trusted SQL: `SELECT COUNT(Id) FROM tags WHERE TagName = 'careers'`
