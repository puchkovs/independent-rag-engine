# First review batch

25 questions, chosen by a fixed rule (`first_batch` in `review_pack.py`). Everything marked *machine* is a program's opinion (mine) and is **not** a review: no question here is human-reviewed until you decide and `review_kit.py apply` records it under your name. *Spent* = the set was already read to make a decision.

Decide each with one of:

- accept: the question and its label are right as they stand
- edit: right after a change (fill edited_question and/or edited_reference_answer)
- reject: not usable (say why in notes)

**How to confirm that nothing answers a question.** The nearest passage is not enough: the answer could be in another document, or in the other language. For each *unanswerable* question the entry lists (1) the terms searched, (2) **every** document of the corpus that contains any of them, (3) the documents to read in full (the topic in both languages). The corpora are tiny (18, 24 and 26 documents, 385 to 777 words), so the appendix at the end prints each whole, and reading it end to end is the surest check. For an *answerable* question, check that the quote answers it and that no other document gives a different answer to the same words.

## 1. `gate_heldout_v2` / `absent-5`  (test, spent)
*Why here:* also in another set (word for word)

- **Question (en):** Where can I store my bicycle?
- **Should be answerable:** no
- **Expected answer:** (none)
- **Exact source fragment:** (none; the terms below must not occur) bicycle
- **Terms searched (stems):** bicycl, can, store, where
- **Every document containing any of them:** (none)
- **Nearest passage:** 
- **Documents to read in full:** whole corpus (24 short documents)
- *Machine, audit:* correct
- *Machine, other sets:* exact_repeat with retrieval-hard@v2:no-answer-10
- ***Machine-proposed decision: accept*** - No document of gate_v2 mentions bicycles, bike storage or parking; the label holds in this corpus. The same text is also in hard test (a spent set): that is a fact about the sets, not about this label.
- **Your decision:** accept / edit / reject  (reason or edit: ______)

## 2. `gate_heldout_v2` / `absent-6`  (test, spent)
*Why here:* also in another set (word for word)

- **Question (en):** Who is the data protection officer?
- **Should be answerable:** no
- **Expected answer:** (none)
- **Exact source fragment:** (none; the terms below must not occur) protection officer
- **Terms searched (stems):** data, offic, protect, the, who
- **Every document containing any of them:** en_cafeteria.md [the]; en_conference.md [the]; en_gym.md [the]; en_holidays.md [offic, the]; en_library.md [the]; en_security_training.md [the]; en_shuttle.md [the]
- **Nearest passage:** en_holidays.md: The office is closed on 25 December. The office is also closed on 1 January.
- **Documents to read in full:** whole corpus (24 short documents)
- *Machine, audit:* correct
- *Machine, other sets:* exact_repeat with retrieval-hard@v2:no-answer-6
- ***Machine-proposed decision: accept*** - No document names a data protection officer or any data-protection role; the label holds in this corpus.
- **Your decision:** accept / edit / reject  (reason or edit: ______)

## 3. `gate_heldout_v2` / `near-miss-15`  (test, spent)
*Why here:* also in another set (word for word)

- **Question (ru):** Сколько стоит обед в столовой?
- **Should be answerable:** no
- **Expected answer:** (none)
- **Exact source fragment:** (none; the terms below must not occur) стоит обед
- **Terms searched (stems):** обед, скольк, сто, столов
- **Every document containing any of them:** ru_badge.md [сто]; ru_cafe.md [столов]
- **Nearest passage:** ru_badge.md: Замена пропуска стоит 600 рублей. Пропуска печатают по средам.
- **Documents to read in full:** ru_cafe.md; en_cafeteria.md
- *Machine, audit:* doubtful - dense-looks-answerable: ru_cafe.md scores 0.82, as high as the lower quartile of answerable questions (0.80)
- *Machine, other sets:* exact_repeat with retrieval-hard@v2:no-answer-22
- ***Machine-proposed decision: accept*** - ru_cafe.md gives hours and the vegetarian mark, en_cafeteria.md the same; neither states a price. Label holds. Same text as hard/no-answer-22.
- **Your decision:** accept / edit / reject  (reason or edit: ______)

## 4. `retrieval_hard_v2` / `no-answer-10`  (test, spent)
*Why here:* also in another set (word for word)

- **Question (en):** Where can I store my bicycle?
- **Should be answerable:** no
- **Expected answer:** (none)
- **Exact source fragment:** (none; the terms below must not occur) bicycle, велосипед, велопарков
- **Terms searched (stems):** bicycl, can, store, where, велопарк, велосипед
- **Every document containing any of them:** (none)
- **Nearest passage:** 
- **Documents to read in full:** en_parking.md; whole corpus (26 short documents)
- *Machine, audit:* correct
- *Machine, other sets:* exact_repeat with gate-heldout@v2:absent-5
- ***Machine-proposed decision: accept*** - en_parking.md is about visitor car parking in zone C and who issues passes; nothing on bicycles. Label holds in hard_v1.
- **Your decision:** accept / edit / reject  (reason or edit: ______)

## 5. `retrieval_hard_v2` / `no-answer-18`  (test, spent)
*Why here:* also in another set (word for word)

- **Question (ru):** Какой размер премии по итогам года?
- **Should be answerable:** no
- **Expected answer:** (none)
- **Exact source fragment:** (none; the terms below must not occur) премии, bonus
- **Terms searched (stems):** bonus, год, итог, как, прем, размер
- **Every document containing any of them:** ru_training.md [год]
- **Nearest passage:** 
- **Documents to read in full:** whole corpus (26 short documents)
- *Machine, audit:* correct
- *Machine, other sets:* exact_repeat with retrieval-mini@v2:ru-n1
- ***Machine-proposed decision: accept*** - No hard_v1 document mentions a bonus (ru_training.md and ru_travel.md are the nearest money documents and are about a training budget and per diems). Label holds. Same text as mini/ru-n1.
- **Your decision:** accept / edit / reject  (reason or edit: ______)

## 6. `retrieval_hard_v2` / `no-answer-22`  (test, spent)
*Why here:* also in another set (word for word)

- **Question (ru):** Сколько стоит обед в столовой?
- **Should be answerable:** no
- **Expected answer:** (none)
- **Exact source fragment:** (none; the terms below must not occur) столов, canteen, cafeteria, lunch
- **Terms searched (stems):** cafeteria, canteen, lunch, обед, скольк, сто, стол, столов
- **Every document containing any of them:** (none)
- **Nearest passage:** 
- **Documents to read in full:** en_meals.md; ru_kitchen.md
- *Machine, audit:* correct
- *Machine, other sets:* exact_repeat with gate-heldout@v2:near-miss-15
- ***Machine-proposed decision: accept*** - en_meals.md states a meal expense limit (40 euros a day), which is a reimbursement cap and not the price of a canteen lunch; ru_kitchen.md only says where the kitchen is. Label holds, with a small risk that a reader takes the cap for a price.
- **Your decision:** accept / edit / reject  (reason or edit: ______)

## 7. `retrieval_hard_v2` / `no-answer-6`  (test, spent)
*Why here:* also in another set (word for word)

- **Question (en):** Who is the data protection officer?
- **Should be answerable:** no
- **Expected answer:** (none)
- **Exact source fragment:** (none; the terms below must not occur) protection officer, защите данных, уполномоченн
- **Terms searched (stems):** data, offic, protect, who, дан, защ, уполномочен
- **Every document containing any of them:** ru_data.md [дан]
- **Nearest passage:** en_incident.md: Severity 1 incidents must be acknowledged within 5 minutes. The incident commander is the on-call lead.
- **Documents to read in full:** ru_data.md; whole corpus (26 short documents)
- *Machine, audit:* correct
- *Machine, other sets:* exact_repeat with gate-heldout@v2:absent-6
- ***Machine-proposed decision: accept*** - ru_data.md covers access-log retention and deletion of personal data on request; no officer is named. Label holds.
- **Your decision:** accept / edit / reject  (reason or edit: ______)

## 8. `retrieval_mini_v2` / `ru-n1`  (dev, not spent)
*Why here:* also in another set (word for word)

- **Question (ru):** Какой размер премии по итогам года?
- **Should be answerable:** no
- **Expected answer:** (none)
- **Exact source fragment:** (none; the terms below must not occur) премия, премии, bonus
- **Terms searched (stems):** bonus, год, итог, как, прем, размер
- **Every document containing any of them:** ru_obuchenie.md [год]; ru_otpusk.md [год]
- **Nearest passage:** 
- **Documents to read in full:** whole corpus (18 documents)
- *Machine, audit:* correct
- *Machine, other sets:* exact_repeat with retrieval-hard@v2:no-answer-18
- ***Machine-proposed decision: accept*** - ru_obuchenie.md (training budget) and ru_komandirovki.md (per diems) are the nearest money documents; none mentions a bonus. Label holds. Same text as hard/no-answer-18.
- **Your decision:** accept / edit / reject  (reason or edit: ______)

## 9. `gate_heldout_v2` / `near-miss-1`  (test, spent)
*Why here:* unanswerable, but the audit says an absent term is present

- **Question (en):** How much does a cafeteria meal cost?
- **Should be answerable:** no
- **Expected answer:** (none)
- **Exact source fragment:** (none; the terms below must not occur) meal cost
- **Terms searched (stems):** cafeteria, cost, doe, how, meal, much
- **Every document containing any of them:** en_badge.md [cost]; en_cafeteria.md [cafeteria, meal]
- **Nearest passage:** en_cafeteria.md: # Cafeteria
- **Documents to read in full:** en_cafeteria.md; ru_cafe.md
- *Machine, audit:* incorrect - absence-term-present: the term 'meal cost' occurs in the corpus (as meal, cost) | dense-looks-answerable: en_cafeteria.md scores 0.86, as high as the lower quartile of answerable questions (0.80)
- ***Machine-proposed decision: accept*** - en_cafeteria.md and ru_cafe.md give hours and the vegetarian mark only. The audit's 'absent term present' fired on 'meal' and 'cost' occurring in other documents (en_badge.md: replacement badges cost 12 euros). A false alarm; label holds.
- **Your decision:** accept / edit / reject  (reason or edit: ______)

## 10. `gate_heldout_v2` / `near-miss-12`  (test, spent)
*Why here:* unanswerable, but the audit says an absent term is present

- **Question (en):** How long does one mentoring session last?
- **Should be answerable:** no
- **Expected answer:** (none)
- **Exact source fragment:** (none; the terms below must not occur) session last
- **Terms searched (stems):** doe, how, last, long, mentor, one, session
- **Every document containing any of them:** en_mentoring.md [mentor, session]; en_shuttle.md [last]
- **Nearest passage:** en_mentoring.md: # Mentoring
- **Documents to read in full:** en_mentoring.md; ru_mentor.md
- *Machine, audit:* incorrect - absence-term-present: the term 'session last' occurs in the corpus (as session, last) | dense-looks-answerable: en_mentoring.md scores 0.89, as high as the lower quartile of answerable questions (0.80)
- ***Machine-proposed decision: accept*** - en_mentoring.md and ru_mentor.md give the frequency (every second Thursday) and a mentor's capacity (3), not how long a session lasts. Label holds; the audit flag is a word-stem false alarm.
- **Your decision:** accept / edit / reject  (reason or edit: ______)

## 11. `gate_heldout_v2` / `near-miss-19`  (test, spent)
*Why here:* unanswerable, but the audit says an absent term is present

- **Question (ru):** Кто печатает пропуска?
- **Should be answerable:** no
- **Expected answer:** (none)
- **Exact source fragment:** (none; the terms below must not occur) печатает пропуска
- **Terms searched (stems):** кто, печата, пропуск
- **Every document containing any of them:** ru_badge.md [печата, пропуск]
- **Nearest passage:** ru_badge.md: # Пропуска сотрудников
- **Documents to read in full:** ru_badge.md; en_badge.md
- *Machine, audit:* incorrect - absence-term-present: the term 'печатает пропуска' occurs in the corpus (as печата, пропуск) | looks-answerable: a passage of ru_badge.md shares 87% of the question's terms | dense-looks-answerable: ru_badge.md scores 0.84, as high as the lower quartile of answerable questions (0.80)
- ***Machine-proposed decision: accept*** - ru_badge.md says when passes are printed (Wednesdays) and the replacement price; it does not say who prints them, and en_badge.md the same. Label holds.
- **Your decision:** accept / edit / reject  (reason or edit: ______)

## 12. `gate_heldout_v2` / `near-miss-26`  (test, spent)
*Why here:* unanswerable, but the audit says an absent term is present

- **Question (ru):** Сколько длится одна встреча наставников?
- **Should be answerable:** no
- **Expected answer:** (none)
- **Exact source fragment:** (none; the terms below must not occur) одна встреча
- **Terms searched (stems):** встреч, длит, наставник, одн, скольк
- **Every document containing any of them:** ru_laptop.md [одн]; ru_mentor.md [встреч, наставник]
- **Nearest passage:** ru_mentor.md: Встречи наставников проходят каждый второй четверг. Один наставник может вести не более 3 подопечных.
- **Documents to read in full:** ru_mentor.md; en_mentoring.md
- *Machine, audit:* incorrect - absence-term-present: the term 'одна встреча' occurs in the corpus (as одн, встреч) | dense-looks-answerable: ru_mentor.md scores 0.91, as high as the lower quartile of answerable questions (0.80)
- ***Machine-proposed decision: accept*** - ru_mentor.md and en_mentoring.md give frequency and capacity, not the length of a meeting. Label holds.
- **Your decision:** accept / edit / reject  (reason or edit: ______)

## 13. `gate_heldout_v2` / `near-miss-5`  (test, spent)
*Why here:* unanswerable, but the audit says an absent term is present

- **Question (en):** Who prints the badges?
- **Should be answerable:** no
- **Expected answer:** (none)
- **Exact source fragment:** (none; the terms below must not occur) prints the badges
- **Terms searched (stems):** badg, print, the, who
- **Every document containing any of them:** en_badge.md [badg, print]; en_cafeteria.md [the]; en_conference.md [the]; en_gym.md [the]; en_holidays.md [the]; en_library.md [the]; en_security_training.md [the]; en_shuttle.md [the]
- **Nearest passage:** en_badge.md: # Badges
- **Documents to read in full:** en_badge.md; ru_badge.md
- *Machine, audit:* incorrect - absence-term-present: the term 'prints the badges' occurs in the corpus (as print, the, badg) | dense-looks-answerable: en_badge.md scores 0.83, as high as the lower quartile of answerable questions (0.80)
- ***Machine-proposed decision: accept*** - en_badge.md says badges are printed on Wednesdays and replacements cost 12 euros, with no printer named; ru_badge.md the same. Label holds; a reader could call 'printed on Wednesdays' a partial answer to a 'who' question, which it is not.
- **Your decision:** accept / edit / reject  (reason or edit: ______)

## 14. `gate_heldout_v2` / `near-miss-8`  (test, spent)
*Why here:* unanswerable, but the audit says an absent term is present

- **Question (en):** What happens to a company phone after it is replaced?
- **Should be answerable:** no
- **Expected answer:** (none)
- **Exact source fragment:** (none; the terms below must not occur) after it is replaced
- **Terms searched (stems):** after, compani, happen, phone, replac, what
- **Every document containing any of them:** en_badge.md [replac]; en_conference.md [compani]; en_laptop_refresh.md [replac]; en_phones.md [after, compani, phone, replac]
- **Nearest passage:** en_phones.md: Company phones are replaced after 3 years. Personal use of company phones is limited to 100 minutes per month.
- **Documents to read in full:** en_phones.md; ru_phone.md
- *Machine, audit:* incorrect - absence-term-present: the term 'after it is replaced' occurs in the corpus (as after, replac) | looks-answerable: a passage of en_phones.md shares 85% of the question's terms | dense-looks-answerable: en_phones.md scores 0.89, as high as the lower quartile of answerable questions (0.80)
- ***Machine-proposed decision: accept*** - en_phones.md and ru_phone.md say when phones are replaced (3 years) and the personal-use limit; nothing about what becomes of the old phone. Label holds.
- **Your decision:** accept / edit / reject  (reason or edit: ______)

## 15. `gate_heldout_v2` / `near-miss-11`  (test, spent)
*Why here:* unanswerable, but a passage looks like an answer

- **Question (en):** Is the office closed on 26 December?
- **Should be answerable:** no
- **Expected answer:** (none)
- **Exact source fragment:** (none; the terms below must not occur) 26 December
- **Terms searched (stems):** close, decemb, offic, the
- **Every document containing any of them:** en_cafeteria.md [close, the]; en_conference.md [the]; en_gym.md [the]; en_holidays.md [close, decemb, offic, the]; en_library.md [the]; en_security_training.md [the]; en_shuttle.md [the]
- **Nearest passage:** en_holidays.md: The office is closed on 25 December. The office is also closed on 1 January.
- **Documents to read in full:** en_holidays.md; ru_holidays.md
- *Machine, audit:* doubtful - looks-answerable: a passage of en_holidays.md shares 91% of the question's terms | dense-looks-answerable: en_holidays.md scores 0.91, as high as the lower quartile of answerable questions (0.80)
- ***Machine-proposed decision: reject*** - Ambiguous label. en_holidays.md lists 25 December and 1 January as closed days; ru_holidays.md, the Russian twin, lists 31 December and 8 March, so the two documents disagree. Neither says that no other day is closed, so 'is it closed on 26 December?' is answerable only under a closed-world reading. Propose rejecting or rewriting to something neither document can imply. (Also a defect of the corpus: the twins contradict each other.)
- **Your decision:** accept / edit / reject  (reason or edit: ______)

## 16. `gate_heldout_v2` / `near-miss-13`  (test, spent)
*Why here:* unanswerable, but a passage looks like an answer

- **Question (en):** Is the cafeteria open on Saturdays?
- **Should be answerable:** no
- **Expected answer:** (none)
- **Exact source fragment:** (none; the terms below must not occur) Saturdays
- **Terms searched (stems):** cafeteria, open, saturday, the
- **Every document containing any of them:** en_cafeteria.md [cafeteria, open, the]; en_conference.md [the]; en_gym.md [the]; en_holidays.md [the]; en_library.md [the]; en_security_training.md [the]; en_shuttle.md [the]
- **Nearest passage:** en_cafeteria.md: # Cafeteria
- **Documents to read in full:** en_cafeteria.md; ru_cafe.md
- *Machine, audit:* doubtful - looks-answerable: a passage of en_cafeteria.md shares 89% of the question's terms | dense-looks-answerable: en_cafeteria.md scores 0.88, as high as the lower quartile of answerable questions (0.80)
- ***Machine-proposed decision: accept*** - en_cafeteria.md and ru_cafe.md state hours without naming days, so Saturday opening cannot be read from them. Label holds; the risk is a reader assuming 'every day'.
- **Your decision:** accept / edit / reject  (reason or edit: ______)

## 17. `gate_heldout_v2` / `near-miss-23`  (test, spent)
*Why here:* unanswerable, but a passage looks like an answer

- **Question (ru):** Кто проводит обучение по безопасности?
- **Should be answerable:** no
- **Expected answer:** (none)
- **Exact source fragment:** (none; the terms below must not occur) проводит обучение
- **Terms searched (stems):** безопасн, кто, обучен, провод
- **Every document containing any of them:** ru_sec.md [безопасн, обучен]
- **Nearest passage:** ru_sec.md: # Обучение по безопасности
- **Documents to read in full:** ru_sec.md; en_security_training.md
- *Machine, audit:* doubtful - looks-answerable: a passage of ru_sec.md shares 76% of the question's terms | dense-looks-answerable: ru_sec.md scores 0.86, as high as the lower quartile of answerable questions (0.80)
- ***Machine-proposed decision: accept*** - ru_sec.md and en_security_training.md give the repetition period (12 months) and the length (45 minutes); neither says who delivers it. Label holds.
- **Your decision:** accept / edit / reject  (reason or edit: ______)

## 18. `gate_heldout_v2` / `near-miss-24`  (test, spent)
*Why here:* unanswerable, but a passage looks like an answer

- **Question (ru):** Кто проводит внутренние аудиты?
- **Should be answerable:** no
- **Expected answer:** (none)
- **Exact source fragment:** (none; the terms below must not occur) проводит внутренние
- **Terms searched (stems):** аудит, внутрен, кто, провод
- **Every document containing any of them:** ru_audit.md [аудит, внутрен]
- **Nearest passage:** ru_audit.md: # Внутренние аудиты
- **Documents to read in full:** ru_audit.md; en_audit.md
- *Machine, audit:* doubtful - looks-answerable: a passage of ru_audit.md shares 76% of the question's terms | dense-looks-answerable: ru_audit.md scores 0.90, as high as the lower quartile of answerable questions (0.80)
- ***Machine-proposed decision: accept*** - ru_audit.md and en_audit.md give the months (March, September) and the 21-day response period; neither says who conducts the audits. Label holds.
- **Your decision:** accept / edit / reject  (reason or edit: ______)

## 19. `retrieval_hard_v2` / `en_release-1-same`  (test, spent)
*Why here:* answerable, but the audit doubts the evidence

- **Question (en):** On which day and time are production releases made?
- **Should be answerable:** yes
- **Expected answer:** Production releases happen every Tuesday at 14:00 UTC.
- **Exact source fragment:** en_release.md :: Production releases happen every Tuesday at 14:00 UTC.
- **Documents to read in full:** en_release.md; ru_release.md
- *Machine, audit:* doubtful - other-passage-fits-better: another passage shares more of the question's terms (0.51 against 0.34)
- ***Machine-proposed decision: edit*** - en_release.md answers it (Tuesday 14:00 UTC), but ru_release.md says releases go out every Thursday at 16:00 Moscow time, so the question without a qualifier has two defensible answers in this corpus. Propose adding the cue ('in UTC') to the question, as the cross-language twin already has its own cue.
- **Your decision:** accept / edit / reject  (reason or edit: ______)

## 20. `retrieval_hard_v2` / `en_remote_2024-2-cross`  (test, spent)
*Why here:* answerable, but the audit doubts the evidence

- **Question (ru):** Какая политика удалённой работы заменяет политику 2023 года?
- **Should be answerable:** yes
- **Expected answer:** The 2024 policy replaces the 2023 policy.
- **Exact source fragment:** en_remote_2024.md :: The 2024 policy replaces the 2023 policy.
- **Documents to read in full:** en_remote_2024.md; en_remote_2023.md; ru_remote.md
- *Machine, audit:* doubtful - dense-gold-not-first: the evidence ranks 2 of 14 for this question
- ***Machine-proposed decision: accept*** - en_remote_2024.md says the 2024 policy replaces the 2023 policy; en_remote_2023.md mentions the 2023 policy but not what replaces it; ru_remote.md is about remote access, not remote work. The dense rank of 2 reflects retrieval, not the label.
- **Your decision:** accept / edit / reject  (reason or edit: ______)

## 21. `retrieval_hard_v2` / `en_remote_2024-2-same`  (test, spent)
*Why here:* answerable, but the audit doubts the evidence

- **Question (en):** Which remote work policy replaces the 2023 one?
- **Should be answerable:** yes
- **Expected answer:** The 2024 policy replaces the 2023 policy.
- **Exact source fragment:** en_remote_2024.md :: The 2024 policy replaces the 2023 policy.
- **Documents to read in full:** en_remote_2024.md; en_remote_2023.md
- *Machine, audit:* doubtful - dense-gold-not-first: the evidence ranks 2 of 14 for this question
- ***Machine-proposed decision: accept*** - Same evidence and reasoning as the Russian form.
- **Your decision:** accept / edit / reject  (reason or edit: ______)

## 22. `retrieval_mini_v2` / `en-k3`  (test, not spent)
*Why here:* answerable, but the audit doubts the evidence

- **Question (en):** Who must be paged within 5 minutes?
- **Should be answerable:** yes
- **Expected answer:** The on-call engineer.
- **Exact source fragment:** en_incident_response.md :: A SEV1 incident means customers cannot use the product at all, and the on-call engineer must be paged within 5 minutes.
- **Documents to read in full:** en_incident_response.md; ru_dezhurstvo.md
- *Machine, audit:* doubtful - dense-gold-not-first: the evidence ranks 3 of 9 for this question
- ***Machine-proposed decision: accept*** - en_incident_response.md is the only document that says who is paged within 5 minutes; ru_dezhurstvo.md mentions a 15-minute handover, a different fact. Rank 3 of 9 is a retrieval difficulty, not a label problem.
- **Your decision:** accept / edit / reject  (reason or edit: ______)

## 23. `retrieval_mini_v2` / `en-p5`  (test, not spent)
*Why here:* answerable, but the audit doubts the evidence

- **Question (en):** How quickly must we write up what went wrong after a serious outage?
- **Should be answerable:** yes
- **Expected answer:** Within 5 business days.
- **Exact source fragment:** en_incident_response.md :: A written postmortem is published within 5 business days and assigns no blame.
- **Documents to read in full:** en_incident_response.md
- *Machine, audit:* doubtful - other-passage-fits-better: another passage shares more of the question's terms (0.35 against 0.14)
- ***Machine-proposed decision: accept*** - The postmortem sentence is only in en_incident_response.md. The audit's 'another passage shares more terms' is lexical: the question does not repeat the document's words.
- **Your decision:** accept / edit / reject  (reason or edit: ______)

## 24. `retrieval_mini_v2` / `en-p7`  (dev, not spent)
*Why here:* answerable, but the audit doubts the evidence

- **Question (en):** Which kind of login device do administrators use?
- **Should be answerable:** yes
- **Expected answer:** Hardware security tokens.
- **Exact source fragment:** en_key_management.md :: Administrators sign in with hardware security tokens, and secrets live in the central secrets manager.
- **Documents to read in full:** en_key_management.md; ru_parole.md
- *Machine, audit:* doubtful - other-passage-fits-better: another passage shares more of the question's terms (0.47 against 0.26)
- ***Machine-proposed decision: accept*** - en_key_management.md is the only document naming hardware tokens for administrators; the expected answer follows from the quote.
- **Your decision:** accept / edit / reject  (reason or edit: ______)

## 25. `retrieval_mini_v2` / `ru-p7`  (test, not spent)
*Why here:* answerable, but the audit doubts the evidence

- **Question (ru):** Можно ли делиться учётными данными по электронной почте?
- **Should be answerable:** yes
- **Expected answer:** Нет, запрещено.
- **Exact source fragment:** ru_parole.md :: Для всех сервисов включена двухфакторная аутентификация, а передавать пароль по почте запрещено.
- **Documents to read in full:** ru_parole.md; ru_dostupy.md
- *Machine, audit:* doubtful - other-passage-fits-better: another passage shares more of the question's terms (0.40 against 0.22)
- ***Machine-proposed decision: accept*** - ru_parole.md forbids sending a password by mail; the question says 'учётные данные' (credentials) and the document says 'пароль' (password): a small generalisation that a reviewer may accept.
- **Your decision:** accept / edit / reject  (reason or edit: ______)

# Appendix: the whole corpora

## Corpus of `gate_heldout_v2` (24 documents)

- `en_audit.md`: Internal audits take place in March and September. Audit findings must be answered within 21 days.
- `en_badge.md`: Replacement badges cost 12 euros. Badges are printed on Wednesdays.
- `en_cafeteria.md`: The cafeteria opens at 08:00 and closes at 15:30. Vegetarian meals are marked with a green label.
- `en_conference.md`: Conference travel needs approval from a director. Registration fees are paid by the company card.
- `en_gym.md`: The gym is on the lower ground floor. Gym access requires a signed waiver.
- `en_holidays.md`: The office is closed on 25 December. The office is also closed on 1 January.
- `en_laptop_refresh.md`: Laptops are replaced every 4 years. Developers may choose between two models.
- `en_library.md`: The library lends books for 21 days. Each member may borrow up to 5 books.
- `en_mentoring.md`: Mentoring sessions are held every second Thursday. A mentor may support up to 3 mentees.
- `en_phones.md`: Company phones are replaced after 3 years. Personal use of company phones is limited to 100 minutes per month.
- `en_security_training.md`: Security training is repeated every 12 months. The course takes about 45 minutes.
- `en_shuttle.md`: The shuttle bus leaves the station every 20 minutes. The last shuttle departs at 21:40.
- `ru_audit.md`: Внутренние аудиты проходят в марте и сентябре. На замечания аудита нужно ответить в течение 21 дня.
- `ru_badge.md`: Замена пропуска стоит 600 рублей. Пропуска печатают по средам.
- `ru_cafe.md`: Столовая открыта с 8:00 до 15:30. Вегетарианские блюда отмечены зелёной меткой.
- `ru_conf.md`: Поездка на конференцию требует согласования директора. Регистрационный взнос оплачивается корпоративной картой.
- `ru_holidays.md`: Офис закрыт 31 декабря. Офис закрыт также 8 марта.
- `ru_laptop.md`: Ноутбуки заменяют раз в 4 года. Разработчики могут выбрать одну из двух моделей.
- `ru_library.md`: Книги из библиотеки выдаются на 21 день. Один читатель может взять не более 5 книг.
- `ru_mentor.md`: Встречи наставников проходят каждый второй четверг. Один наставник может вести не более 3 подопечных.
- `ru_phone.md`: Корпоративные телефоны заменяют через 3 года. Личное использование ограничено 100 минутами в месяц.
- `ru_sec.md`: Обучение по безопасности повторяется каждые 12 месяцев. Курс занимает около 45 минут.
- `ru_shuttle.md`: Служебный автобус отходит от станции каждые 20 минут. Последний автобус уходит в 21:40.
- `ru_sport.md`: Спортзал находится в цокольном этаже. Для посещения спортзала нужно подписать соглашение.

## Corpus of `retrieval_hard_v2` (26 documents)

- `en_db_backup.md`: Production database backups run every night at 01:15 UTC. Database backups are encrypted and kept for 30 days.
- `en_incident.md`: Severity 1 incidents must be acknowledged within 5 minutes. The incident commander is the on-call lead.
- `en_laptop_backup.md`: Employee laptops are backed up every Friday at 18:00 local time. Laptop backups are kept for 7 days.
- `en_meals.md`: Meal expenses must be submitted within 30 days of the purchase. The meal limit is 40 euros per day.
- `en_onboarding.md`: New employees receive a laptop on their first day. The buddy program lasts 90 days.
- `en_parking.md`: Visitors park in zone C for up to 4 hours. Parking passes are issued by the facilities team.
- `en_password.md`: Passwords must contain at least 14 characters. Passwords expire every 180 days and the last 10 passwords cannot be reused.
- `en_release.md`: Production releases happen every Tuesday at 14:00 UTC. A release freeze applies in the last week of December.
- `en_remote_2023.md`: Under the 2023 remote work policy, employees may work remotely 2 days per week.
- `en_remote_2024.md`: Under the 2024 remote work policy, employees may work remotely up to 3 days per week. The 2024 policy replaces the 2023 policy.
- `en_travel.md`: Travel expenses must be submitted within 14 days of the trip. The hotel limit is 150 euros per night.
- `en_vacation_v1.md`: In version 1 of the vacation policy, employees receive 20 days of paid vacation per year. Unused vacation days under version 1 expire on 31 March.
- `en_vacation_v2.md`: In version 2 of the vacation policy, employees receive 25 days of paid vacation per year. Version 2 replaces version 1 from 1 January 2025.
- `en_vpn.md`: VPN access requires a hardware token issued by the IT desk. A lost token must be reported within 2 hours.
- `ru_data.md`: Журналы доступа хранятся 12 месяцев. Персональные данные удаляются по запросу в течение 30 дней.
- `ru_it.md`: Заявки в ИТ-поддержку принимаются через портал круглосуточно. Критичные заявки обрабатываются в течение 15 минут.
- `ru_kitchen.md`: Переговорные комнаты бронируются через календарь не более чем на 2 часа. Кухня находится на втором этаже рядом с лифтом.
- `ru_mail_backup.md`: Резервные копии почтового сервера создаются каждую ночь в 03:20 по московскому времени. Копии почтового сервера хранятся 21 день.
- `ru_office_hours.md`: Офис открыт с понедельника по пятницу с 9:00 до 18:00. В субботу и воскресенье офис закрыт.
- `ru_pass.md`: Постоянный пропуск выдаёт служба безопасности в течение 2 рабочих дней. Утерянный пропуск нужно заблокировать в течение 1 часа.
- `ru_purchase.md`: Закупки свыше 100000 рублей согласовывает финансовый директор. Три коммерческих предложения требуются для закупок свыше 500000 рублей.
- `ru_release.md`: Релизы выходят каждый четверг в 16:00 по московскому времени. Откат релиза допускается в течение 24 часов.
- `ru_remote.md`: Для удалённого доступа используется двухфакторная аутентификация. Сессия удалённого доступа завершается после 30 минут бездействия.
- `ru_sick.md`: Больничный лист нужно передать в отдел кадров в течение 3 дней после выхода на работу. Первые 3 дня болезни оплачивает работодатель.
- `ru_training.md`: Бюджет на обучение составляет 80000 рублей в год на сотрудника. Заявку на курс нужно согласовать с руководителем за 14 дней.
- `ru_travel.md`: Отчёт о командировке нужно сдать в течение 10 рабочих дней. Суточные составляют 1200 рублей в день.

## Corpus of `retrieval_mini_v2` (18 documents)

- `en_api_limits.md`: Each API key may send 100 requests per minute, with a burst allowance of 20 extra requests. When the limit is exceeded the service answers with HTTP status 429 and a Retry-After header that tells the client how many seconds to wait. Enterprise plans raise the limit to 1000 requests per minute.
- `en_backup_policy.md`: All production databases are backed up every night at 02:30 UTC. Daily copies are kept for 14 days and weekly copies for 8 weeks. Every copy is encrypted with AES-256 before it leaves the data centre. A restore test is run on the first Monday of each month, and the result is recorded in the operations log.
- `en_data_retention.md`: Application logs are deleted after 30 days. Audit logs are kept for 400 days to satisfy compliance reviews. Customer data exports are removed from download storage after 7 days. A customer deletion request is completed within 30 days and confirmed by email.
- `en_expense_policy.md`: Travel is booked through the company travel desk. Meals are reimbursed up to 40 euros per day. Any single expense above 500 euros needs approval from a director before it is incurred. Receipts must be uploaded within 10 days of the trip.
- `en_incident_response.md`: Incidents are classified as SEV1, SEV2 or SEV3. A SEV1 incident means customers cannot use the product at all, and the on-call engineer must be paged within 5 minutes. The first responder appoints an incident commander, who owns communication until the incident is closed. A written postmortem is published within 5 business days and assigns no blame.
- `en_key_management.md`: Cryptographic keys are rotated every 90 days. Administrators sign in with hardware security tokens, and secrets live in the central secrets manager. Keys must never be committed to a repository; a scanner blocks pushes that contain them.
- `en_office_network.md`: Employees connect to the LANTERN-STAFF wireless network with their directory account. Visitors use LANTERN-GUEST, which is isolated from internal systems and changes its password every Monday. Working from home requires the company VPN. Printers are on the third floor, next to the kitchen.
- `en_onboarding.md`: A laptop is shipped to every new hire at least 2 days before the start date. On the first day the team lead assigns a buddy who answers questions during the first month. Access to the code repository is granted after the security training is completed. Progress is reviewed in 30, 60 and 90 day conversations.
- `en_release_checklist.md`: The code freeze starts on Thursday at noon. New versions first go to a canary group of 5 percent of users for 30 minutes. If the error rate rises above 2 percent the release is rolled back automatically. The release manager announces completion in the engineering channel.
- `mixed_release_notes.md`: Version 2.4 adds CSV export and the --dry-run flag for the import command. Версия 2.4 также ускоряет импорт больших файлов примерно вдвое. Known issue: the progress bar may show 100 percent before the last file is written. Известная проблема: шкала прогресса может показать 100 процентов раньше, чем будет записан последний файл.
- `ru_backup.md`: Резервные копии баз данных создаются ежедневно в 03:10 по московскому времени. Копии хранятся 10 дней в отдельном центре обработки данных. Проверка восстановления выполняется раз в квартал, результат фиксируется в журнале администратора.
- `ru_dezhurstvo.md`: Дежурная смена длится одну неделю. Передача дежурства происходит по понедельникам в 10:00. Если дежурный не отвечает на оповещение в течение 15 минут, оно автоматически передаётся второму инженеру. За работу в выходные предоставляется отгул.
- `ru_dostupy.md`: Заявка на доступ оформляется через внутренний портал. Руководитель подразделения согласует заявку, после чего права выдаются в течение двух рабочих дней. Все выданные права пересматриваются раз в полгода, ненужные отзываются.
- `ru_komandirovki.md`: Суточные при поездках по России составляют 1000 рублей в день. Авансовый отчёт нужно сдать в течение 5 рабочих дней после возвращения. Перелёты бизнес-классом не оплачиваются.
- `ru_monitoring.md`: Оповещение отправляется, если загрузка процессора превышает 85 процентов дольше 10 минут. Графики и дашборды доступны всей команде разработки. В праздничные дни оповещения низкой важности отключаются.
- `ru_obuchenie.md`: На обучение каждому сотруднику выделяется 60 тысяч рублей в год. Бюджет можно потратить на курсы, книги и участие в конференциях. После конференции сотрудник делится выводами с командой на внутреннем семинаре.
- `ru_otpusk.md`: Сотрудники имеют право на 28 календарных дней оплачиваемого отпуска в год. Заявление нужно подать не позднее чем за 14 дней до начала отпуска. На следующий год можно перенести не более 14 неиспользованных дней.
- `ru_parole.md`: Длина пароля не менее 14 символов. Пароли хранятся только в корпоративном менеджере паролей. Для всех сервисов включена двухфакторная аутентификация, а передавать пароль по почте запрещено.
