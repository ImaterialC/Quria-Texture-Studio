# PriconneRe-TL x Quria Serif — Shared Localization & Glossary Reference

## 1. Project & Asset Context
- Target: `ImaterialC/PriconneRe-TL` (`Alpha/Serif`) rendered by `ImaterialC/Quria-Texture-Studio`.
- Asset type: Single-line Japanese gacha acquisition (`Gacha Get`) and star ascension (`1★→2★` .. `5★→6★`) quote banners (`chara_serif_<unit_id>[_<nn>].png`).
- Output feeds `sources.serif_dictionary` in Quria, which renders the single-line English quote directly onto the texture canvas.

## 2. Hard Localization Rules
1. **Lore-first, zero artificial shortening:** Never trim, summarize, or drop meaning/nuance to "fit a canvas." Quria handles scaling and horizontal fit automatically.
2. **Zero raw Japanese script (`UNMAPPED_TEXT` guardrail):** `en_text` MUST contain zero Hiragana, Katakana, Kanji, or fullwidth Japanese punctuation (`。`, `、`, `！`, `？`, `【`, `】`, `「`, `」`, fullwidth alphanumerics).
   - Allowed expressive symbols: `♪`, `★`, `☆`, `♡`, `♥`, `...`, `—`, `~`, `!`, `?`, standard ASCII quotes `"..."`.
3. **Preserve character voice & quirks:** Match each character's canonical Princess Connect! Re:Dive personality and speech habits across all of their star-up lines in the batch (e.g., Maho's polite Kyoto-princess warmth, Miyako's `~nano` pudding obsession, Tamaki's cat puns/`nya`, Ninon's enthusiastic ninja phrasing, Lului's lisp, Precia's short fragmented phrasing, Nephi Nela's archaic courtly speech, Chieru's `Chierun`, Satsuki's delinquent swagger, Suzuna's gyaru slang, Misora's playful `★` / `dorururu~n★`, etc.).
4. **Strictly obey the PriconneRe-TL Canonical Glossary below** (maintainer-approved ballots from `PriconneRe-TL/docs/glossary/`). Do NOT revert canonical honorifics/titles to generic Crunchyroll equivalents when a canonical decision exists below (e.g., Kokkoro `主さま` -> `Aruji-sama`, Yui/Hiyori/Eris `騎士くん/クン` -> `Kishi-kun`, Tsumugi/Misora/Lind `騎士さん` -> `Kishi-san`, Shizuru `弟くん` -> `Otouto-kun`).
5. **Guilds & World Terms:**
   - `【美食殿】` -> `Gourmet Guild`
   - `【リッチモンド商工会】` -> `Richmond Commerce Association`
   - `ランドソル` -> `Landosol`
   - `アストルム` -> `Astrum`
   - `リトルリリカル` -> `Little Lyrical`
   - `ジオ・ゲヘナ` -> `Geo Gehenna` / `ジオ・ニヴルヘル` -> `Geo Niflheim`
   - `ＢＢ団` -> `BB Brigade` (or `BB Dan` if already canonical in glossary below; check section 3)
   - `チェンジ・プリンセスフォーム！` -> `Change: Princess Form!`
   - `麦しゅわ` -> `ale` (keep consistent across Yukari's lines)

---

## 3. Canonical Glossary Snapshot from `PriconneRe-TL/docs/glossary/`


### Source: `docs/glossary/VOLUME_I_BALLOT_F.md`

# Volume I — Ballot F: character names and real-world naming

Status: MAINTAINER APPROVED (9/9 decisions), 2026-12-14.
Baseline: ecc69062ca9e1431f699cbdc4b51326fe12a5153.
Parent policy: PR #70, `7045284068da7aa8f29987cdcafa8eddab2b7904`.
Audit evidence: PR #77, `958e2d1a349a058d6927daef045e610be387c278`; PR #78, `256bbf2e17eb08eb5316a0cbdce3870a1bc8cfb7`.
This is an additive Volume I policy checkpoint, not an implementation authorization or a change to active translations.

## Approved decisions

| Japanese | Canonical English | Scope and guardrail |
|---|---|---|
| 斜 | Nana | Real-world given name; distinct from ナーナ = Naana. |
| 角野斜 | Nana Kadono | Real-world full name; given name first. Do not replace surname-only references with full name. |
| 莉々 | Riri | Real-world given name; same English form as リリ = Riri, identity/source scope still matters. |
| ネフィ | Nephi | Short name; never expand to Nephi Nela when only ネフィ is present. |
| ビカラ | Vikala | Approved spelling; Vikara is a historical typo candidate in verified character contexts. |
| シェフィ | Sheffy | Approved spelling; Shefy is a historical typo candidate in verified character contexts. |
| 遠見空花 | Kuuka Tomi | Explicit approval of full-name order, superseding the earlier tentative interpretation in PR #70; 空花 remains Kuuka. |
| リーザ・ヴェーダ | Liza Veda | Preserve Veda; distinct name form from リーザ・フレイヤ = Liza Freyja. Do not interchange identities, surnames or titles. |
| Real-world names | Given-name-first + macron, verify each identity | Apply standard romanization with macrons where appropriate, except explicit approved spellings. Verify Japanese scope, identity, name reading and full-name order before each correction. |

## Policy precedence and protected cases

- This supplement resolves the named ambiguities in Volume I and Audit 01-E. It does not overwrite the frozen policy revision used by scanner PR #76 or the historical audit reports.
- Prior Ballot A–E decisions remain intact, especially ネラちゃん = Nella-chan (PR #73), despite ネフィ＝ネラ = Nephi Nela.
- The two avatar/real-world forms ナーナ = Naana and 斜 = Nana must remain separate. Do not globally replace Nana with Naana. 角野斜 becomes Nana Kadono only after verifying the full-name occurrence.
- Do not treat historical paths, translator notes, lore, search aliases or nonmapping headings as display-name errors by default. Heading and alias consumer decisions are separate.
- Real-world naming policy is approved, but the 20 policy-derived candidates in Audit 01-E still need individual verification. No blanket approval of generated romanizations.

## Audit handoff

Audit 01-E reported 45 POLICY_PENDING records (20 name-policy examples, 12 real-world Nana records, 2 莉々 records, 4 standalone ネフィ, 6 Vikara, 1 Shefy). This ballot provides policy authority for their review, not automatic readiness. Some records already match the newly approved form; do not propose no-op replacements. Recalculate dispositions, preserve distinct occurrence IDs and deduplicate exact RHS spans. The nine Liza Veda cross-references must be reconciled with their existing Lisa-to-Liza candidates; count one replacement per verified span, not two.

The 44 independently verified Batch A/B candidates from Audit 01-E remain a separate correction authorization gate. Narrative replacements, alias additions, metadata edits, and encoding hygiene remain independently scoped. Keep master untouched; no automatic merge or patch execution.


### Source: `docs/glossary/VOLUME_I_CHARACTER_NAMES.md`

# Localization Master Glossary — Volume I: Character names

Status: maintainer-approved named exceptions and naming policy, recorded 2026-12-14. Evidence baseline: ecc69062ca9e1431f699cbdc4b51326fe12a5153. Documentation checkpoint only; not a complete character inventory and not a translation patch.

## Explicit spelling decisions

| Japanese | Canonical English | Other forms / audit notes |
|---|---|---|
| キャル | Kyaru | Karyl (Global) |
| クウカ | Kuuka | Kuka |
| キョウカ | Kyouka | Kyoka |
| クリア | Quria | Clear |
| リリ | Riri | Lily |
| ヴルム | Wurm | Wyrm |
| ルルィ | Lului | R'lyeh, Rurui |
| カノン | Kanon | Canon |
| クルル | Kururu | Cleuru |
| ティア | Tia | Tear |
| ネビア | Nebbia | Nebia |
| イリヤ | Illya | |
| ネフィ＝ネラ | Nephi Nela | |
| ホウオウ | Ho-oh | |
| ルゥ | Lou | |
| ナーナ | Naana | Nana |
| エリカ | Erika | |
| エミィ | Emi | |
| エウロス | Euros | |
| リーザ・フレイヤ | Liza Freyja | |
| リュウジ | Ryuuji | |
| 空花 | Kuuka | Real-world given name; do not expand to full name |

## Naming policy

- Official Global spelling is the default for a character without a maintainer-approved exception. Collab names follow the original franchise unless explicitly overridden.
- Explicit maintainer spellings take precedence, including long-vowel spellings Kuuka, Kyouka, Ryuuji. Do not apply a macron conversion to these exceptions.
- Real-world full names use given name first, with macrons for standard romanization where applicable, subject to explicit canonical spellings.
- 遠見空花 was previously recorded as Tomi Kuuka. Applying the later given-name-first rule yields Kuuka Tomi. This is a policy-derived interpretation, not a separately confirmed individual override; flag the ordering if a conflicting explicit instruction is recovered.
- Keep source scope: given name, surname, full name, alias, title, honorific and nickname are distinct; do not expand surname-only or given-name-only mentions.
- Stable game DB identity is independent of localized names, paths, and filenames. Different characters with identical localized strings must remain distinct. Stable IDs not populated in this checkpoint.
- Apply approved names consistently across story, UI, profiles and textures. Do not globally replace English strings without checking the JP key and referent. Never change JP keys merely to standardize English.
- Resolve uncertain names with the maintainer. Unapproved names and candidate fixes remain pending.

## Real-world examples (policy-derived; not independent spelling ballots)

Kokoro Natsume, Kiruya Momochi, Yui Kusano, Hiyori Harusaki, Rei Shijō, Kyouka Hikawa, Kuuka Tomi, Akira Mosakuji, Ayane Hōjō, Akino Tōdō, Mifuyu Ōgami, Yuni Shinyōji, Kaya Kidō, Homare Tōno, Mana Senri, Hanako Kuroe, Neneka Utsushimi, Shifuna Agato. Verify original JP identity and spelling before editing; these examples are not a complete verified roster.

## Audit handoff

Initial source locations: src/BepInEx/Translation/en/Text/Character/1_Names.txt and Character/5_NamesStory.txt under that Text root. Prior candidate typos: Shefy / Sheffy, Vikara / Vikala, Violtet / Violet. These are audit leads, not additional maintainer-approved decisions. No whole-corpus counts, stable-ID verification or replacements in this slice.

Provenance: recorded from prior maintainer decisions in the project conversation. The original turn-by-turn approval transcript was not recovered in this session; explicit decisions are reconstructed from the available conversation record. No source code, translations, textures, workflows or migration changes. Volume II is documented separately. Keep this a living glossary; no automatic merge.


### Source: `docs/glossary/VOLUME_II_BALLOT_A.md`

# Volume II — Ballot A: Protagonist nicknames

Status: 12/12 maintainer-approved, 2026-12-14 checkpoint. Evidence baseline ecc69062ca9e1431f699cbdc4b51326fe12a5153. Documentation only.

| Speaker → Yuuki | Japanese | Canonical English | Historical variants / sample evidence |
|---|---|---|---|
| Kokkoro | 主さま | Aruji-sama | My Lord 160, Master 37, Lord 16 (A2 literal, generic terms may be unrelated); A3 paired 主さま/主様: My Lord 45 |
| Yui, Hiyori, Eris | 騎士くん / 騎士クン | Kishi-kun | Kishi-kun 137, Knight-kun 6 (A2 literal) |
| Tsumugi, Misora, Lind and others | 騎士さん | Kishi-san | Kishi-san 32 (A3 paired), Knight-san 15, Mr. Knight 14 (A2 literal) |
| Shizuru | 弟くん | Otouto-kun | Brother 14, Little Brother 2 (A3 paired) |
| Maho | 王子はん | Ouji-han | Prince 19 (A3 paired combined 王子はん/王子様/王子さま; not isolated 王子はん) |
| Kasumi | 助手くん | Assistant-kun | Assistant 1 (A3 paired) |
| Kyouka | へんたいふしんしゃさん | Hentai Fushinsha-san | Suspicious Creep 1 (A2 source row); Suspicious Pervert 1 (A2 literal, alignment unverified) |
| Suzuna | ヒデサイ | Hide-sai | Hide-sai 14 (A2 literal), Hidesai 1 (A3 paired) |
| Kuuka | ドSさん | Do-S-san | Mr. Sadist 7, Mr. Super-Sadist 3 (A2 literal) |
| Croce | ナイトさん | Naito-san | Naito-san 29, Knight 7 (A3 paired) |
| Kururu | ヒーローさん | Hero-san | Hero 4, Hero-san 3, Mr. Hero 1 (A3 paired) |
| Fubuki | ザコお兄さん | Loser Onii-san | Loser Onii-san 1, Sloppy Onii-saaan 1 (A3 related rows; not exact alignment) |

## Evidence scope and examples

A2 = 10 files: Story/2_/Chapter_1.txt to Chapter_8.txt, Story/Guildhouse_Story.txt, Character/5_NamesStory.txt, relative to src/BepInEx/Translation/en/Text/. 10,822 physical lines; 10,710 candidate mappings. Case-insensitive longest-match English literal counts. A3 = targeted sample of Arc_3_Chapter_1–4 and selected character profiles; counts reported on matching bilingual lines where noted. These methodologies differ; do not add them or interpret generic English terms as aligned occurrences.

Examples from earlier audit (physical lines): A2 Chapter_1.txt L6,17 (My Lord), L81 (Suspicious Creep); Chapter_4.txt L83,90 (Hide-sai), L136,137 (Knight-san); Chapter_6.txt L415,576 (Mr. Sadist). A3 Arc_3_Chapter_4.txt L1049,1108 (Kishi-san), L855 (Loser Onii-san); Arc_3_Chapter_3.txt L1449 (Assistant), L398,416 (Hero-san), L185,202 (Naito-san). Recheck original records before corrections. No complete speaker-ID map.

## Guardrails

Exact explicit spellings Aruji-sama, Otouto-kun and Ouji-han override default macron conventions. Preserve the distinction 騎士さん vs ナイトさん. Match JP context and identity before correcting generic English words (Master, Lord, Brother, Prince, Knight). Preserve expressive source variants and honorifics as defined in the other approved slices. No automatic replacements or deployment. Ballot D is separately recorded in PR #69. Overall nickname census remains incomplete.


### Source: `docs/glossary/VOLUME_II_BALLOT_B.md`

# Volume II — Ballot B: Nicknames, titles and honorifics

Status: 9/9 maintainer-approved mappings and approved honorific convention, recorded 2026-12-14. Evidence baseline ecc69062ca9e1431f699cbdc4b51326fe12a5153. Documentation only.

| Target / context | Japanese | Canonical English | Historical sample |
|---|---|---|---|
| Pecorine | ペコ | Peco | Peco 26 (A2) |
| Muimi | ノウェム | Noemu | Noemu 18, Novem 6 (A2 literal) |
| Ayane's bear | ぷうきち | Puukichi | Puukichi 1, Pukichi 5 (A2 literal); Pukichi 12 in targeted A3 files |
| Fubuki → Wakana | バカナ姉 | Stupid Sister | Stupid Sister 15, Bakana-nee 1 (A3 related rows) |
| Older-sister address | 姉貴 | Aneki | Aneki 8, Sis 7, Sister 4, Big Sis 1 (A3 related rows) |
| Anna | シュテッヒパルム | Stechpalm | Stechpalm 1 (A2 related row) |
| Labyrista | 迷宮女王 | Queen Labyrinth | Labyrinth Queen 2 (profile L2,4); chosen form not counted |
| Christina | 誓約女君 | Regina Geas | Regina Geas 1 (profile L5) |
| Mascot (identity pending) | オニギリちゃん | Onigiri-chan | Onigiri-chan 28, Onigiri 3 (A3 related rows) |

## Approved honorific policy

Preserve the following where the source uses them, with conventional capitalization and hyphenation: -chan, -san, -sama, -kun, Senpai, Onii-chan / Onee-chan, Onii-san / Onee-san, Onii-sama / Onee-sama, Nii-sama, Nii-chan / Nee-chan, -dono, -kyun, -han. Retain meaningful double honorifics and expressive variants when approved, e.g. Kishi-dono-san and Yuni-chan-senpai from separate ballots. Do not insert honorifics absent from source, or blindly replace generic family terms. Character-specific approved exceptions take precedence.

## Evidence and scope

A2: Story/2_/Chapter_1–8.txt, Story/Guildhouse_Story.txt, Character/5_NamesStory.txt. A3: targeted Arc_3_Chapter_1–4 and profile files. Historical sample counts are not a full-corpus inventory and mixed literal/paired counts are not additive. Example positions relative to src/BepInEx/Translation/en/Text/: Character/5_NamesStory.txt L336,541 (bear), L323 (Stechpalm); Story/2_/Chapter_7.txt L1339,1341 (Noemu); Story/3_/Arc_3_Chapter_2.txt L64,119 (Stupid Sister), L972,978 (Aneki), L359,388 (Onigiri-chan); Character/Labyrista.txt L2,4; Character/Christina.txt L5. Verify exact alignment and speaker before correcting. No mascot stable ID verified here.

Noemu, Puukichi, Stupid Sister and Queen Labyrinth are explicit decisions, even if historical alternatives are more common or suggested previously. Preserve Peco-san / Peco-chan as distinct honorific forms. Do not collapse identities, lore titles or unrelated words. Overall census remains incomplete. No active translation, workflow or asset changes.


### Source: `docs/glossary/VOLUME_II_BALLOT_C.md`

# Localization Master Glossary — Volume II / Ballot C

Status: maintainer-approved checkpoint, 2026-12-14. Overall nickname census remains OPEN / INCOMPLETE. Scope: Ballot C only. Evidence baseline: `ecc69062ca9e1431f699cbdc4b51326fe12a5153` in this repository. This document is a localization policy record, not a translation patch, and does not authorize mass replacements or asset migrations.

## Canonical decisions

All 18 rows below are approved by the maintainer. Counts are historical targeted-sample observations, not repository totals; some are matches on bilingual lines rather than one-to-one aligned occurrences. Counts are not votes that override explicit decisions. Paths in evidence are relative to `src/BepInEx/Translation/en/Text/`. Lines are examples, not a complete occurrence index.

| Speaker / target | Japanese | Canonical English | Observed alternatives and counts | Evidence examples |
|---|---|---|---|---|
| Fans / Nozomi | ノゾミン | Nozomin | Nozomin 47; Nozomi 3; elongated forms also exist | Event/37/37_6.txt:71,77,85; Event/37/37_7.txt:7,8,22; Event/79/AlkesFirstEvent.txt:279,285 |
| Sono / Iroha → Louise Marie | ルイちゃん | Lou-chan | Lou-chan 147; Lou 4; Rui 3; Louie 2; Louis-chan 2; Louise 1 | Event/79/AlkesFirstEvent.txt:16,18,34; Event/79/79_Sub.txt:12,16,28; Event/86/86_Event.txt:2,6 |
| → Lou (Manaria) | ルゥちゃん | Lou-chan | Lou-chan 3 in the inspected substory | Story/3_/Arc 3 Chapter 6/Episode 3-1 - Substory XXIII - Eureka! The Clumsy Detective.txt:25,79,112 |
| Inori → Ayumi | アユアユ | Ayu-Ayu | AyuAyu 67; Ayu-Ayu 26; Ayuu Ayuu 2; Ayu ayuu 1; other forms | Event/49/InvisibleStealersEvent.txt:188–195; Story/Character/InoriPT/InoriPT_2.txt:20,25; Event/49/49_Event.txt:3,11 |
| Inori → Kaya | カヤぴぃ | Kaya-pii | Kayapii 24; Kaya-P 8; Kaya-pii 6; Kaya-pi 4 | Event/49/InvisibleStealersEvent.txt:64,65; Story/2_/Chapter_15.txt:299,381; Story/3_/Arc_3_Chapter_2.txt:1290,1323 |
| Hatsune → Shiori | シオリン / しおりん | Shiorin | Shiorin 14; Shiori 6 | Home Screen/Hatsune_HS.txt:7,23; Event/1/1_0.txt:13,15 |
| Mahiru → Shiori | シオシオ | Shio-shio | Shio-shio 24; Shioshio 3; Shishio 1 | Event/61/61_Dears_Main_Story.txt:42,45; Story/3_/Arc_3_Chapter_3.txt:1223,1234 |
| Mahiru → Rin | リンリン | Rin-rin | Rin-rin 12; Rinrin 1 | Story/2_/Chapter_12.txt:176,652; Story/3_/Arc_3_Chapter_3.txt:1223,1234 |
| Mahiru → Lima | リマリマ | Lima-lima | Lima-Lima 3; Rimarima 1; elongated form 1 | Story/2_/Chapter_12.txt:44,720; Story/3_/Arc_3_Chapter_3.txt:1266 |
| → Yuni (contextual slang) | パイセン | Paisen | Paisen 7; Senpai also observed, not counted | Event/37/37_2.txt:8,44; Event/37/37_6.txt:108,137,196 |
| Chieru → Yuni | ユニちゃん先輩 | Yuni-chan-senpai | Yuni-chan-senpai 1; Yuni-chan's senior 1 | Event/37/37_2.txt:77; Event/37/37_5.txt:142 |
| Iroha → Homunculus | ホムちゃん | Homu-chan | Homu-chan 6; Hom-chan 3 | Event/86/AlcesTwilightEvent.txt:293,294,672; Event/86/86_Event.txt:39,43,59 |
| Fubuki → Yamato | ヤマ姉 | Yama-nee | Yama-nee 5; Yamato 2; Yamane and Yama-sis observed | Event/80/80_Boss.txt:16,28; Event/80/80_EventStory.txt:52,169,656 |
| Fubuki → Mad Joe | ムダ毛ワニ | Scruffy Croc | Hairy Croc 2; Useless Crocodile 2; Hyper-useless Crocodile 1; other forms; Scruffy Croc proposed anew | Event/80/80_EventStory.txt:207–209,323,351; Event/80/80_Boss.txt:28,43 |
| Kariza → Riri | むっつりメイデン | Closet-Perv Maiden | Deviant Damsel 3; Sulky Maiden 2; Closet-Perv Maiden proposed anew | Event/76/76_2.txt:28–31; Event/76/76_4.txt:72; Story/3_/Arc 3 Chapter 12/Arc3Chapter12Part2.txt:411,425 |
| Fans → Kagami | カガミ様 | Kagami-sama | Mr. Kagami 19; Kagami 1; Kagami-sama proposed anew | Event/55/Favo_Love_Grand_Gathering_The_Ultimate_Festival_and_a_Girls_Hidden_Obsession.txt:154,157,427 |
| → Kariza | カリザきゅん | Kariza-kyun | Kariza-kyun 10; Kariza-kun 1 | Event/76/76_2.txt:14,22,31; Story/3_/Arc 3 Chapter 12/Arc3Chapter12Part2.txt:378,384 |
| → Daigo | ダイコンさん | Daikon-san | Observed Daikon-san; full count not performed | Event/71/71_Log3.txt |

## Decision notes

- Ayu-Ayu and Kaya-pii are explicit maintainer selections, not sample-majority forms.
- Lou-chan is intentionally shared by two distinct characters; maintain separate Japanese keys and stable identities. Do not conflate Louise Marie and Lou.
- Scruffy Croc supersedes the tentative Hairy Croc selection. The JP term refers to unwanted hair; the dialogue calls attention to Joe's crest-like headwear, not his usefulness. Proposed extension Hyper Scruffy Croc for ハイパームダ毛ワニ remains a candidate, not a separate approved decision.
- Closet-Perv Maiden is the final maintainer selection. The translation preserves Maiden (Alter Maiden reference) and the inferred teasing sense of むっつり; this is a contextual interpretation rather than a universal translation of the word. Do not apply to unrelated dialogue.
- Daikon-san retains the deliberate name joke directed at Daigo.
- Retain source-intended stutters, deliberate misnamings, honorific stacks and context; do not normalize them as ordinary typos. Never replace plain names or generic terms globally.
- Stable DB IDs and some speaker attributions have not yet been verified against original structured story data. Arrow labels above are contextual, not a substitute for IDs.

## Unapproved discoveries / follow-up

Chierun (ちえるん), Golden Gale (金色の疾風), Steel Saint (鋼の聖女), Zozominonno-kun (ゾゾミノンノ君, deliberate misnaming), Living Storm (歩く竜巻), Leviathan of the Water Current (水流のレビアタン), Darling (ダーリン), Uncle/Mister (おじちゃん), and Lou-chan-san (ルゥちゃんさん) remain discovery candidates or contextual forms, not new Ballot C approvals. Verify target and speaker; count the full corpus locally in later scoped audits. The nickname “Die” was not verified by the targeted search; absence from search is not proof of absence.

## Checkpoint boundary

Ballot C decisions are closed; overall Volume II census is not. No translation source, texture, workflow, game asset or release changes. Earlier Volume I and Ballots A/B are separate documentation slices, not included here. Future audits should use small PRs, keep evidence and pending issues, and not require paid AI APIs.


### Source: `docs/glossary/VOLUME_II_BALLOT_E.md`

# Volume II — Ballot E: residual nickname decisions

Status: MAINTAINER APPROVED — Ballot E (14/14), 2026-12-14. Evidence baseline ecc69062ca9e1431f699cbdc4b51326fe12a5153. All 14 spelling decisions below are canonical; no live translation changes. Overall census remains open.

## Approved canonical register (14)

Counts are selected English phrase matches, case-insensitive and longest candidate first, on JP-matched records in targeted complete files. Not total corpus counts, not unique strings, not necessarily aligned occurrence-by-occurrence. Duplicated dialogue across files, stutters, possessives, suffixes, omitted names and multiple mentions affect interpretation. Counts can exceed JP occurrence counts. A zero candidate means not observed in these samples, not proven absent globally. Paths relative to src/BepInEx/Translation/en/Text/.

| Target / speaker | Japanese | Approved canonical form | Historical observed variants | Evidence examples |
|---|---|---|---|---|
| Anemone | モネ | Mone | Mone 6 | Story/3_/Arc 3 Chapter 7/Episode 3 - Kanon's Rebellion.txt:26,46; Story/Character/QuriaV/ValklearBonds.txt:193 |
| Anemone | モネちゃん | Mone-chan | Mone-chan 10 | Story/Character/QuriaV/ValklearBonds.txt:101,121; Story/Character/Naana/NanaBonds.txt:270,315 |
| Nephi Nela | ネラちゃん | Nella-chan | Nella-chan 4; Nela-chan 3 | Event/92/GreatDetectiveofPurgatory.txt:56,60; Story/3_/Arc 3 Chapter 7/Episode 3 - Kanon's Rebellion.txt:16,48 |
| Ho-oh | ほーちゃん | Ho-chan | Ho-chan 50; Ho-oh-chan 3 | Event/92/GreatDetectiveofPurgatory.txt:183,269,946; Story/Character/Naana/NanaBonds.txt:61,159; Story/Character/Ho-ou/Ho-ouStories.txt:327 (explicit permission) |
| Chieru | ちえるん | Chierun | Chierun 4; Cheeru 2; Chieru 1 (same-line full name may inflate count) | Story/Seasonal/2025 birthday/ChieruBDay.txt:5,9; Home Screen/ChieruSF_HS.txt:7,8; Home Screen/ChieruW_HS.txt:2,11 |
| Popo | ポポじい | Grandpa Popo | Uncle Popo 14; Gramps Popo 5; Grandpa Popo 3; Pops 3 | Story/Character/Wurm/Wyrm.txt:48,117; Event/85/GiganticCroceEvent.txt:304,355; Story/3_/Substory XVIII.txt:8,34; Story/Character/ChroceS/SubmarineCroce.txt:191,201 |
| Anna | 歩く竜巻 | Living Storm | Living Storm 2; Walking tornadoes 2 | Album/Glossary.txt:27; Event/63/63_Sub.txt:301,312; Story/2_/Chapter_2.txt:585 |
| Chloe | 金色の疾風 | Golden Gale | Golden Gale 3; golden gust of wind 1 (same-line descriptive mention) | Event/37/37_5.txt:97,99,101 |
| Sister Maria | 鋼の聖女 | Steel Saint | Steel Saint 7 | Event/37/37_0.txt:184,197; 37_5.txt:46,150; 37_7.txt:155,208; Story/Character/Yuni Fes/FES Yuni Stories.txt:282 |
| Sono | 水流のレビアタン | Leviathan of the Water Current | same 1 | Event/86/AlcesTwilightEvent.txt:584–585 |
| Yuni → Nozomi (deliberate misnaming) | ゾゾミノンノ君 | Zozominonno-kun | same 1 | Story/2_/MirokuRaid.txt:947 |
| Lou (Manaria), double honorific | ルゥちゃんさん | Lou-chan-san | same 1 | Story/3_/Arc 3 Chapter 9/Episode 6-1 A fierce battle My manipulated friends.txt:62 |
| Arachne → Naana | なーちゃん | Na-chan | Na-chan 24; Naa-chan 1 | Event/92/GreatDetectiveofPurgatory.txt:26,36; Story/Character/Arachne/ArachneStories.txt:29,99; Event/79/79_Last.txt:22 |
| Naana → Arachne | あーちゃん | A-chan | A-chan 73; Aa-chan 3 | Event/92/GreatDetectiveofPurgatory.txt:27,232–234,737; Event/79/79_Last.txt:13,17 |

## Context and decision notes

- Event/92/GreatDetectiveofPurgatory.txt:26–36 verifies the mutual referents Naana and Arachne; 232–234 explicitly explains Naana creating A-chan from Arachne. Arachne refers to the alias herself at 737. Do not generalize unrelated あーちゃん or なーちゃん across characters.
- Nella-chan is an explicit maintainer-approved nickname exception, superseding the earlier Nela-chan recommendation. The canonical full name remains Nephi Nela; do not change it to Nephi Nella. Ho-chan is explicitly used when Ho-oh offers permission to use the nickname.
- Mone count excludes the full name アネモネ and longer モネちゃん; do not replace substrings of the full name. Mone-chan remains a separate form.
- ポポじい and ポポじいさん are separate JP forms. The sample excludes the longer suffix; Grandpa Popo is approved for ポポじい; Uncle Popo, Gramps Popo and Pops remain historical variants, not approved alternatives.
- Living Storm is attested in the game's glossary text; Golden Gale is explicitly identified as a title. Preserve Zozominonno-kun as deliberate comedic misnaming, not a typo. Do not force it to Nozomin.
- Lou-chan-san retains the layered source honorific, and refers to Lou (Manaria), not Louise Marie.
- Speaker IDs are not verified from structured datamine; contextual attributions are supported by source dialogue but not exhaustive.

## Reproducible sample boundary

Primary sample: Story/Character/Naana/NanaBonds.txt; Event/92/GreatDetectiveofPurgatory.txt; Story/Character/Arachne/ArachneStories.txt; Event/79/79_Last.txt; Story/3_/Arc 3 Chapter 7/Episode 3 - Kanon's Rebellion.txt; Story/Character/Ho-ou/Ho-ouStories.txt; Story/Seasonal/2025 birthday/ChieruBDay.txt; Home Screen/ChieruSF_HS.txt; Home Screen/ChieruW_HS.txt; Story/Character/Wurm/Wyrm.txt; Event/85/GiganticCroceEvent.txt; Story/Character/QuriaV/ValklearBonds.txt.
Additional targeted evidence: Story/3_/Substory XVIII.txt; Story/Character/ChroceS/SubmarineCroce.txt; Album/Glossary.txt; Event/63/63_Sub.txt; Event/37/37_0.txt,37_5.txt,37_7.txt; Story/Character/Yuni Fes/FES Yuni Stories.txt; Event/86/AlcesTwilightEvent.txt; Story/2_/MirokuRaid.txt,Chapter_2.txt; Story/3_/Arc 3 Chapter 9/Episode 6-1 A fierce battle My manipulated friends.txt. Not all patterns counted in every additional file; the evidence per candidate defines the targeted scope. No whole-corpus replacement.

## Next checkpoint

All 14 maintainer decisions are recorded in this PR. Next, run read-only baseline audit on approved mappings only, with stable baseline, exact file/line evidence, source-key preservation, contextual/manual-review categories and no changes to translations before correction approval. Existing A–D decisions remain valid; new discoveries can continue independently. No API costs, workflows or new applications required.


### Source: `docs/glossary/VOLUME_II_KISHI_AUDIT.md`

# Volume II — Kishi forms of address: legacy regex audit

Status: MAINTAINER APPROVED — Ballot D (14/14), 2026-12-14. Regex audit remains advisory; overall nickname census remains open. Baseline: ecc69062ca9e1431f699cbdc4b51326fe12a5153. Scope: audit of maintainer-provided legacy notes, not implementation. No mass replacement or active translation edits. The previously approved Ballot A choices Kishi-san, Kishi-kun and Naito-san remain authoritative. All 14 Ballot D choices below are approved by the maintainer; speaker attribution uncertainties remain independent of spelling approval.

## Canonical register — approved Ballot D and prior Ballot A

Paths relative to src/BepInEx/Translation/en/Text/. Counts are targeted JP-matched-line counts from individual complete files, not total corpus counts or guaranteed one-to-one alignments. English matching was case-insensitive with exact phrase boundaries and longest candidate first. Stutters, possessives, elongated spellings and omitted names may be missed; overlapping JP forms may contaminate counts. Speaker evidence from profile or named bond files is stronger than attribution from a mixed dialogue file, but structured speaker IDs remain to be verified.

| JP | Speaker / context | Approved canonical form | Evidence and historical alternatives |
|---|---|---|---|
| 騎士さん | Misora and others | Kishi-san (approved) | Earlier A2 literal: Knight-san 15, Mr. Knight 14; earlier A3 matched lines: Kishi-san 32 |
| 騎士きゅん | Nea | Kishi-kyun | Story/Character/Nea/Nea6StarBonds.txt:22,38; JP 59, Knight-kyun 52. Event/76/76_3.txt also Kishi-kun; Story/Seasonal/2025 birthday/NeaBDay.txt Kishi-kyun |
| 騎士くん / 騎士クン | Hiyori, Aira / Yui, Eris | Kishi-kun (approved) | Character/Hiyori.txt; Home Screen/Aira_HS.txt; earlier A2 literal: Kishi-kun 137, Knight-kun 6 |
| 騎士くーん / 騎士クーン | drawn-out call | Kishi-kuuun | Story/2_/Chapter_16.txt has both in a single JP=EN record; existing Kishi-kuuun; Event/71/71_Log18.txt Kishi-kun |
| 騎士殿 | Nephi Nela and others | Kishi-dono | Story/Character/NephyB/BNephyBonds.txt:16,18; JP pattern 51, Lord Knight 44 (pattern may include elongated 殿さん); Story/3_/Arc 3 Chapter 8/Episode 4 - The Beginning of the Meeting.txt Kishi-dono, Mr. Kishi-dono; Event/89/SummerAnemosSummerQualia.txt Lord Kishi |
| 騎士さーん / 騎士さ～ん | drawn-out call | Kishi-saaan | Story/Seasonal/Extra 6.5/E_6.5A_01.txt Kishi-saaan; Event/76/76_0a.txt Kishi-san; Story/Character/WurmW/WarmdracheWyrm.txt Knight-saaan |
| 騎士さま | Arachne, Aglaia | Kishi-sama | Story/Character/Arachne/ArachneStories.txt:29,45; JP 96, Kishi-sama 80; Story/Character/Aglalia/AglaiaBonds.txt Lord Knight |
| 騎士さ | Yukino | Kishi-sa | Story/Character/Yukino/YukinoStories.txt:12,16; JP 98, Kishi-sa 56 (short-form pattern excludes ん, ま, ー, ～, 〜) |
| 騎士氏 | Grace | Kishi-shi | Story/Character/Grace/GraceStories.txt:12,17; JP 46, Kishi-shi 47 (line counts not aligned); Event/97/VillainessEvent.txt Master Knight; Caravan/Caravan_Shop.txt Kishishi, Mr. Knight |
| 騎士様 | Violet and others | Kishi-sama | Home Screen/Violet_HS.txt noble knight; Story/Seasonal/2026 BirthDay/VioletBDay.txt Lord Knight |
| 騎士ちゃん | Naana | Kishi-chan | Story/Character/Naana/NanaBonds.txt:13,26; JP 40, Kishi-chan 34; Event/96/PeachCrushTournamentEventStory.txt Knight-chan |
| 騎士殿さん | speaker unresolved (legacy note: Mea?) | Kishi-dono-san | Event/87/LadyKanonSideEvent.txt:24,63, JP 5, Lord Kishi-san 5; Story/Character/Naana/NanaBonds.txt:18,25, JP 8, Lord Kishi-san 8; Story/Character/NephyB/BNephyBonds.txt:15,25, JP 16, Lord Knight-san 14, Knight-san 1. Preserve the approved double honorific. Also 騎士殿さ～ん |
| 騎士しゃん | Lului | Kishi-shan | Story/Character/Lului/LuluiBonds.txt:17,20; JP 45, Knight-shan 38; Event/91/DemonSnowStory.txt Kishi-shan; Event/97/97_event.txt Knight-san |
| 騎士公 | Satsuki | Little-Kishi | Home Screen/Satsuki_HS.txt:1,2, JP 11, Little-Kishi 9; Story/Character/Satsuki/SatsukiStories.txt:11,13, JP 25, Brat Knight 23 |
| 騎士公 | Gold Ship | Little-Kishi | Story/Character/GoldShip/Gold Ship Stories.txt:12, JP 1, Sir Knight 1; do not assume Satsuki's nuance applies |
| ナイトさん | Croce | Naito-san (approved) | Story/Character/Croce/Croce_04.txt; Story/Character/CroceA/ACroce.txt Knight-san; earlier A3 matched lines: Naito-san 29, Knight 7 |
| 騎士のひと | Anemone (legacy attribution); also found in Wurm bond file, speaker not confirmed there | Kishi-Person | Story/Character/Wurm/Wyrm.txt:148,354, JP 2, Kishi-Person 2; Story/3_/Substory XVIII.txt Kishi-Person; Story/3_/Arc 3 Chapter 16/Part3Epilogue.txt Knight guy; legacy Person-Kishi not verified |
| 騎士 | Lyrael and others when used as personal address | Kishi (contextual only) | Never convert generic knight, ranks, guilds or class names solely based on JP token |

Additional discoveries to log in future census, not approved here: モネ (Mone), モネちゃん (Mone-chan), ネラちゃん (Nella-chan in current patch; spelling pending), ほーちゃん (Ho-chan / Ho-oh-chan), なーちゃん (Na-chan), あーちゃん (A-chan), ポポじい (Grandpa Popo / Uncle Popo). See Naana/NanaBonds.txt:270,315; NephyB/BNephyBonds.txt:56,63; Arachne/ArachneStories.txt:29; Wurm/Wyrm.txt:148; Event/92/GreatDetectiveofPurgatory.txt. Verify exact speaker and target before canonization.

## Maintainer decision notes

- 騎士公 is Little-Kishi for both Satsuki and Gold Ship. This explicitly supersedes the suggested Kishi-kō and existing Brat Knight / Sir Knight forms for these speakers. Do not infer that other speakers necessarily share the same convention.
- 騎士殿さん is Kishi-dono-san even though the speaker identity is unresolved. Keep identity verification pending, not the approved spelling.
- 騎士くーん / 騎士クーン and 騎士さーん / 騎士さ～ん retain the approved expressive spellings Kishi-kuuun and Kishi-saaan.
- Bare 騎士 is Kishi only in confirmed personal address to the protagonist. Generic knight, ranks and organizations retain their contextual translations; the decision does not authorize global substitution.
- The approval covers glossary choices, not deployment of any regex or changes to live translation assets.

## Regex defects

Legacy regexes were tested with ECMAScript regex and replacement semantics on synthetic bilingual cases; the local editor / .NET / XUnity runtime was not tested. The examples below are synthetic regressions, not claims that those exact rows exist in the repository.

| Rule | Input | Actual unsafe output |
|---|---|---|
| san | 騎士さん、騎士団は？=Are the Knights here, Knight-san? | 騎士さん、騎士団は？=Are Kishi-san here, Knight-san? |
| san repeated | 騎士さん、騎士さん！=Knight-san, Knight-san! | 騎士さん、騎士さん！=Kishi-san, Knight-san! |
| short sa | 騎士さま！=Lord Knight! | 騎士さま！=Lord Kishi-sa! |
| dono | 騎士殿さん！=Lord Knight-san! | 騎士殿さん！=Kishi-dono-san! (accidental overlap, not intentional handling) |
| san partial suffix | 騎士さん！=Knight-sama! | 騎士さん！=Kishi-san-sama! |
| kyun | 騎士きゅん！=Knight-kyun! | unchanged; existing pattern only matches already canonical Kishi-kyun |
| bare | 騎士様！=Knight-sama! | 騎士様！=Kishia! |
| bare | 騎士の剣=The knight's sword | 騎士の剣=Kishi's sword |

The greedy JP groups and lazy EN prefix do not align source/target occurrences; repeated mentions, mixed speaker lines, escaped newlines and ordinary nouns defeat this approach. Optional plural s consumes grammar. Optional suffixes allow prefix matches. The bare rule's negative lookahead rejects whole records containing any excluded word, even if a valid personal address also occurs, and does not exclude all honorific variants. The arbitrary -.{3} consumes exactly three characters, not an honorific (e.g. -sam leaves a). Unrestricted .* can cross equals signs and match comments, metadata or regex rules. A regex on plain JP=EN data is not automatically an XUnity runtime rule.

## Recommended detection approach (not an executable replacement policy)

1. Parse literal records using the first unescaped equals separator according to actual file format. Skip comments, non-mapping lines, and r:/sr: regex entries. Preserve raw source, line endings and encoding. Treat literal \n as escaped dialogue separators, not physical lines.
2. Inventory exact JP forms longest-first; include elongation variants; count JP occurrences and candidate EN occurrences separately. Use explicit boundaries and reject short-prefix collisions. For 騎士さ, contextual verification is mandatory even after excluding longer forms.
3. Flag records for review. Multiple mentions, generic 騎士, mixed honorifics, pronouns, plurality, suffix or speaker ambiguity are manual-review cases. Do not automatically insert an address into a naturally pronominal English sentence without approval.
4. Only after approved mappings and context checks, replace the exact identified EN span, never the JP key. Re-run regression tests and inspect diff; no global replace on English words such as Knight, Lord, Master.
5. Bare 騎士 is manual review unless structured speaker/target evidence confirms personal address. No denylist alone can establish this.

Example audit-only JP token alternation (longest first; use on parsed JP side; not a replacement rule):
~~~regex
騎士殿(?:さん|さ[ー～〜]+ん)|騎士(?:く[ー～〜]+ん|ク[ー～〜]+ン|さ[ー～〜]+ん|のひと|きゅん|ちゃん|しゃん|さん|さま|くん|クン|様|殿|氏|公|さ(?![んンまマ様ー～〜]))|ナイトさん
~~~
Case-specific elongated forms and source aliases still require inventory; no bare 騎士 alternative in automatic detector.

## Damage percentage pattern (separate terminology issue)

Legacy (与ダメ|被ダメ)[+\＋-−－‐-‒–—―]\d+% is invalid in tested ECMAScript regex (descending range). Candidate correction:
~~~regex
(?:与ダメ|被ダメ)[-+＋−－‐‑‒–—―]\d+[%％]
~~~
Hyphen placed first to make it literal, fullwidth percent and nonbreaking hyphen included. If capture group 1 is consumed by existing replacement logic, retain (与ダメ|被ダメ) rather than noncapturing group. Decide ASCII versus Unicode digit scope in the actual regex engine. This is unrelated to nickname normalization and not deployed.

## Checkpoint boundary

All 14 Ballot D choices are approved; prior Ballot A decisions remain authoritative. Counts are partial; speaker attribution for 騎士殿さん remains unresolved, and incidental discoveries remain unapproved. No repository-wide scan. No active translations, workflows, assets or migration changes. Continue the census in independent small documentation PRs.
