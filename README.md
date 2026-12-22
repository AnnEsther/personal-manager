# Work manager

The **Inbox manager** works here too. He's a separate program (`..\email-agent`) that sorts your unread email. The main manager decides when he and everyone else run, so only one of them uses the AI model at a time.

A main manager with eleven managers under him: Work, Health, Housekeeping, Kitchen, Pets, Relationships, Marriage, Money, Personal growth, Errands and admin, and Outfit. Each keeps his own tasks, sends his own morning email and has his own page on your private task board. The AI model runs on this PC. The managers work at 8 AM, at 10 PM, and when a reply comes in during the day.

- **Morning:** Inbox goes first and sends his digest. Then each manager with something for you sends his own email. The main manager's overview comes last, with the three tasks that matter most.
- **During the day:** every 30 minutes the main manager checks for your replies (and the inbox's). When one has come in, a pop-up asks before the AI starts. Also reply to any one of them about everything at once. The main manager passes each part to the right person.
- **Night:** tasks you approved from your inbox are added, every manager updates his own list, you get one kind wrap-up from the main manager, and the board is updated.

## How it works

### The pieces
You reply by email. The main manager splits each reply between the eleven managers. They share one AI model on this PC, keep everything in `data\`, and publish the locked board.

```mermaid
flowchart TB
    you["You<br/><small>replies in plain words</small>"] --> gmail["Gmail<br/><small>emails both ways</small>"]
    gmail --> main["Main manager<br/><small>splits replies, sums up</small>"]
    main --> team
    subgraph team["Eleven managers, each with his own tasks, email and page"]
        direction LR
        work[Work] ~~~ health[Health] ~~~ house[Housekeeping] ~~~ kitchen[Kitchen] ~~~ pets[Pets]
        rel[Relationships] ~~~ marriage[Marriage] ~~~ money[Money] ~~~ growth[Growth]
        errands[Errands] ~~~ outfit[Outfit]
    end
    team --> ai["Local AI<br/><small>gpt-oss, on this PC</small>"]
    team --> data["data folder<br/><small>tasks, trackers, XP</small>"]
    team --> board["Board<br/><small>encrypted, on gh-pages</small>"]
    classDef ai fill:#EEEDFE,stroke:#534AB7,color:#3C3489
    classDef mgr fill:#E1F5EE,stroke:#0F6E56,color:#085041
    class main,ai ai
    class work,health,house,kitchen,pets,rel,marriage,money,growth,errands,outfit mgr
```

### A day
Purple steps use the AI. The reply check uses none until a reply has come in, and then asks you first.

```mermaid
flowchart TB
    subgraph m["8:00 morning"]
        m1[Read late replies] --> m2[Inbox digest] --> m3["Plans and notes<br/><small>each manager, then the main one</small>"] --> m4[Emails and board]
    end
    subgraph d["Every 30 minutes"]
        d1["Look for replies<br/><small>no AI, takes seconds</small>"] --> d2{"Pop-up with sound<br/><small>start, snooze, or wait 1 min</small>"}
        d2 -->|start or no answer| d3["Read the reply<br/><small>10 to 15 minutes</small>"] --> d4[Board updated]
        d2 -->|snooze| d5[Asks again later]
    end
    subgraph n["10:00 night"]
        n1[Read replies] --> n2["Night email<br/><small>warm note, one question</small>"] --> n3[Plan tomorrow] --> n4[Board updated]
    end
    classDef ai fill:#EEEDFE,stroke:#534AB7,color:#3C3489
    classDef ask fill:#FAEEDA,stroke:#854F0B,color:#633806
    class m1,m2,m3,d3,n1,n2,n3 ai
    class d2 ask
```

### What happens to a reply
The AI only proposes. Plain code checks each change against your own words before anything is saved, so the AI can't invent tasks, dates or numbers.

```mermaid
flowchart TB
    r["Your reply<br/><small>one email, any topics</small>"] --> s["Main manager<br/><small>each part to the manager it's about</small>"]
    s --> p["That manager's AI<br/><small>proposes changes, quoting you</small>"]
    p --> c{"Code checks it<br/><small>your words, ids, dates, numbers</small>"}
    c -->|matches| ok["Saved<br/><small>tasks, tracker, XP</small>"]
    c -->|doesn't| no["Refused<br/><small>asked about in the night email</small>"]
    classDef ai fill:#EEEDFE,stroke:#534AB7,color:#3C3489
    classDef check fill:#FAEEDA,stroke:#854F0B,color:#633806
    classDef good fill:#E1F5EE,stroke:#0F6E56,color:#085041
    classDef bad fill:#FAECE7,stroke:#993C1D,color:#712B13
    class s,p ai
    class c check
    class ok good
    class no bad
```

**Who does what with a reply.** A manager only works on a reply when part of it is about him. It doesn't matter which email you replied to: that one is only a hint for sentences that could belong to anyone. Managers with nothing in the reply don't use the AI at all.

**At night every manager takes part.** Each one's regular tasks roll forward to tomorrow, whether or not you wrote to him. A manager plans tomorrow with the AI only if he has tasks for tomorrow and no plan for them yet. Otherwise there's nothing to plan.

## Set up
Run these in PowerShell from this folder.

**0. Your settings.** The four settings files are kept out of the repository, because they're about you. Placeholder copies are in `examples\`, and they're used until you make your own. Copy them to this folder, then fill them in:
```powershell
Copy-Item examples\*.toml . -Exclude (Get-ChildItem *.toml).Name
```
Your tasks and trackers go in `data\`, which also stays on this PC.

**1. Save your login and website passphrase.** They're stored in Windows Credential Manager. Never paste them into a chat or file.
```powershell
.\.venv\Scripts\python.exe agent.py setup
```

**2. Add your current tasks.** Write them in your own words. You can also put them in your first reply.
```powershell
.\.venv\Scripts\python.exe agent.py add "Finish the sales report by Friday, urgent. Feed Milo every day. Call Mum on Sunday."
```

**3. Preview the morning emails.** This sends nothing. The styled versions are saved in `data\preview`.
```powershell
.\.venv\Scripts\python.exe agent.py morning --dry-run
```

**4. Set up the website.**
1. Create a new, empty, **public** repository on GitHub, with no README.
2. Put its address in `config.toml` under `[site]`.
3. Publish the board:
   ```powershell
   .\.venv\Scripts\python.exe agent.py publish
   ```
4. In the repository, open Settings > Pages. Choose **Deploy from a branch**, then **gh-pages** and **/ (root)**. The board has that branch to itself; the code is on main.

**5. Turn on the schedule:** everyone at 8:00 AM, reply checks every 30 minutes, and reply reading, website and night email at 10:00 PM. This replaces the inbox digest's own schedule.
```powershell
powershell -ExecutionPolicy Bypass -File .\install_tasks.ps1
```
Add `-Morning 07:30 -Evening 21:00` for other times, or `-Remove` to turn it off.

## Your evening reply
Reply to any of the day's emails in your own words, or press **Write my update** in one. For example:

> Finished the report, slides half done. Walked Milo and did the laundry. We're out of rice. New: car needs an oil change by the 28th.

- One reply covers all eleven managers. Only the inbox digest needs its own reply, like "delete 1, 3", because it works with commands. Don't put task updates in that one.
- To decide yourself who gets something, start a line with his name, like `Kitchen: we're out of rice`. Everything under it goes to him, until the next name.
- Use a task's id, like W4, when two tasks have similar names.
- For something regular, say how often: "water the plants every Sunday", "flea tablet every month". It comes back by itself each time you say it's done.
- The night email lists what was recorded, and asks about anything unclear or anything the main manager couldn't place. To correct something, say so in your next reply.
- A weekday name means the next one. "By Friday", written on a Friday, means a week later.
- No reply means everything carries over.

### When you reply during the day
Every 30 minutes from 8:15 AM to 10 PM the main manager looks for new replies, waking the PC if it's asleep. Overnight, the 10 PM and 8 AM runs read them. Looking uses no AI. When he finds one, a pop-up appears on top of everything in the middle of your main screen, with a sound:

- **Start now** reads it straight away. It uses the graphics card for about 10 to 15 minutes per reply, then updates the board.
- **Snooze for** 15 minutes, 30 minutes, 1, 2 or 4 hours, if you need the graphics card yourself. He asks again when the time is up. Closing the pop-up with X snoozes for 15 minutes.
- If you don't answer within a minute, he goes ahead.

**Several replies at once.** One check collects every new reply, and one pop-up covers them all. They're read one after another, oldest first, so later news corrects earlier news. Each step is saved as it goes, so if the PC sleeps halfway, the next check carries on without doing anything twice. Allow 10 to 15 minutes per reply.

**Finished replies move to Processed.** Once every part of a reply has been recorded, its whole conversation (your reply and the email it answered) gets Gmail's **Processed** label and leaves your inbox. Nothing is deleted: it's under Processed in Gmail's side menu, and still in Sent and All Mail. A reply that couldn't be read yet stays in the inbox until it is. If you reply again in the same conversation, Gmail brings it back to the inbox and it's filed again once recorded. To change the label, set `processed_folder` under `[mail]` in `config.toml`, or set it to `""` to turn this off. The Inbox manager does the same with replies to his digest. He checks for them every 30 minutes too, and tasks you approve there reach the managers at that same check, not only at the morning and night runs.

**Read or unread doesn't matter.** The managers look for your replies in your Sent folder and remember each one once it's handled. They never mark emails read. Two things to keep in mind:

- Don't delete a reply from Sent before it has been read. Afterwards is fine.
- Reply within 7 days (`reply_days` in `config.toml`). Replies to older task emails are ignored, so the latest email is easiest. The reply code at the end of the subject (`wm…`, or `ref…` for the Inbox digest) is how a reply finds its email, so leave it there.

The night email at 10 PM still comes as usual and lists everything recorded that day. The 8 AM and 10 PM runs don't ask first. To see the pop-up without reading anything, run `.\.venv\Scripts\python.exe alert.py`.

## Your managers
They're listed in `managers.toml`: what each one covers, how he talks, and how many tasks he gives you a day. To add one, copy a block and change it. Keep each `key` and `prefix` as they are once he has tasks.

### Inbox
He isn't in `managers.toml`, because he sorts email rather than keeping tasks. His settings and guide are in `..\email-agent`.

- His digest suggests tasks he finds in your email. Reply `add T1, T3` **to the digest** to approve them. The right manager gets each one at the next run, and it goes to Errands if it isn't clear whose it is.
- An approved task can only ever be added as a new task. Whatever an email says, it can't finish or change the ones you have.
- Delete email only by replying to his digest. The other managers can't read, delete or move your email.
- If he can't run, the others still send, and the overview says your inbox wasn't checked.
- To leave him out, set `enabled = false` under `[inbox]` in `config.toml`.

### Their styles
Every page and email shares one woodland palette (moss, forest, wine, plum, midnight, parchment and aged gold) and serif type. Each manager has his own scene from the same world:

- Overview: a candlelit library window onto the forest.
- Work: a dark-wood desk with a brass lamp.
- Health: a mountain trail at dawn.
- Housekeeping: a cottage hearth.
- Kitchen: a rustic kitchen with drying herbs.
- Pets: your dog on a mossy path with fireflies.
- Relationships: a moonlit table for two.
- Marriage: two gold rings on an open book, by candlelight, with lavender.
- Money: Lakshmi's lotus, coins and elephants on deep green.
- Personal growth: you reading under an old tree, crowned with monarchs.
- Errands: an apothecary cabinet with sealed letters.
- Outfit: an open wardrobe.

More about the look:
- Colours, fonts and headlines are in `styles.py`, and every text colour is checked for a contrast of at least 4.5:1.
- The drawings are in `art.py`. After changing one, run `.\.venv\Scripts\python.exe art.py` to redraw the email pictures.
- A manager you add yourself has a plain design until you give him a style.

### What they know about you
`profile.toml` holds what every manager may know: your name, your partner, your pet, your style and colours, your goals, your savings goal, and how they should speak to you. It stays on this computer and never goes on the board. It holds no medical or body details. Edit it whenever something changes.

## Trackers
Seven managers also keep a tracker. You fill it in by mentioning things in your evening reply; there's nothing to open or tap. Try: "30 minutes of strength, squats at 95 lb. Slept 7 hours. Changed the sheets in bedroom 1. The spinach is going bad, need rice. Took Milo to the market, he was unsure but treats helped. Sam and I cooked dinner together. Read 40 pages of my book."

| Manager | Tracks | How it's worked out |
|---|---|---|
| Health | Workouts (strength, jump rope, Surya Namaskar, yoga, walks and more), lifts, hikes, sleep, energy 1 to 5, steps, weight, calories in and out | Only numbers you wrote. Emails put strength and activity first, and show weight only if you gave it in the last week. He never comments on weight or calories |
| Housekeeping | 24 jobs across 2 bedrooms, 2 bathrooms, 2 patios, kitchen and living room | A job is 100% when just done, 70% when it's due again, then falls to 0. Rooms and the house are averages of the jobs you've reported |
| Kitchen | Food at home, use soon, past its date, shopping list, food thrown away | If you don't give a date, he guesses from how long that food usually keeps and says so. Check food yourself before eating it |
| Pets | Your pet's walks, training skills, a training diary, and outings with how she coped (calm, unsure or stressed) and what helped | A day of practice adds 4% to a skill, 6% if it went well, 2% if it was hard. Or say a number: "recall is at 60%" |
| Relationships | Love level for each person, and a circle with you in the middle | Love level starts at 60%, gains 15% for each day in touch and slips a little every other day. In the circle, people move outwards each day until you talk again |
| Marriage | What you did for your partner and your marriage (kind words, help, gifts, affection, plans and surprises), time together, and real talks | Care level starts at 50%, gains 12% on each day you did something for your marriage and slips 4% on each day you didn't. It only counts what you report doing. It doesn't measure how good a wife you are, or how either of you feels. He writes to you when 3 days have passed with nothing reported |
| Personal growth | Books (pages, finished), time on knitting, watercolour, writing, singing and study, and your reflections | "Read 30 pages" counts toward the one book you're reading. Answers to the night's question are kept |
| Money | Your total savings, and a ring toward your goal | Only a total you give, like "savings are at 12,400". Spending is never counted as savings |

Name people the same way each time. Corrections work by reply too, such as "steps yesterday were 9,000", "I don't need rice any more" or "love level with Priya is 80". A walk, a finished job or a contact can't be removed by reply, so fix those in `data\managers`.

Change rooms, jobs, how often they're due, food shelf life, the weight and distance units, or the workouts goal in `trackers.toml`. Your pet's name is in `profile.toml`. The savings goal is in `profile.toml`.

## Outfit
Every morning he picks an outfit from your clean clothes. His wardrobe starts empty and grows from your replies:

> Did laundry, clean now: black skinny jeans, white silk blouse, grey wool sweater. Wore the red dress, my husband loves it on me. Date night on Saturday.

He chooses in this order, and a lower step never overrules a higher one:
1. **Useful:** clean, right for how warm it feels, dry in rain or snow, suited to the day, and no heels when the dog needs walking.
2. **Fashion:** colours that go together, one pattern at most, pieces and colours you love, nothing you've just worn.
3. **Sexy:** pieces you feel sexy in or your husband loves, then cuts like wrap, lace or heels.

Fixed rules build the outfits. The AI only picks between the ones that pass and explains why, so he can't suggest something you don't own or that's in the wash.

- **Plans:** he reads tasks due that day, like a party, date night, wedding or gym, and adds a second outfit. Or tell him: "office on Monday".
- **After you wear something:** say "wore what you suggested", or name the pieces. Tops and dresses go to the wash after one wear. Jeans and sweaters last three.
- **What suits you:** "I love emerald", "I don't like yellow", "the grey sweater is very warm", "the pencil skirt is uncomfortable, I don't like it". Pieces and colours you dislike are left out.
- He also warns you when clean tops or bottoms run low, and points out clothes you haven't worn for a month.
- He reads words, not photos.

**Weather:** save your town once. Without it he still works, but ignores the weather.
```powershell
.\.venv\Scripts\python.exe agent.py place "Denver, Colorado"
```
The town's name is sent once to Open-Meteo to look it up, and then only a rough position (to about 10 km) for the daily forecast. Your clothes stay on this PC and in the locked part of your board.

## The game
Everything you report earns points (XP). Points are never taken away.

| What you do | XP |
|---|---|
| Finish a task | 30 high, 20 medium, 10 low, 10 for a routine |
| Finish it on time | +10 |
| Move a task forward | 5 |
| Clear a manager's whole list for the day | +15 |
| Send an evening update | 10 |
| Report something he tracks (steps, a walk, a call, laundry) | 5 each, up to 30 a day per manager |

- **Levels:** you have one overall, and one with each manager, each with its own titles. Each level takes a bit more than the last.
- **Streaks:** days in a row with some XP. One missed day in a week is forgiven.
- **Badges:** 19 to earn. The board shows how close you are to each.
- **Health** gives XP for reporting, never for a weight, calorie or lift number, so eating less or lifting more earns nothing extra.

The rules are in `game.py`. The AI has no part in the points. Your steps goal is in `trackers.toml`.

## Their moods
Every manager is honest but never harsh. When something is stuck, he says so plainly, offers a reason only as a guess, and gives you a choice: make it smaller, move it, or let it go. At night the main manager is warm and asks one optional question to reflect on. Each manager's mood depends only on his own tasks, so Work can be proud while Housekeeping is stuck. His mood changes the headline, the coloured strip, what comes first, and the light in the picture (calm, golden or soft rain; never a storm):

| Morning | When |
|---|---|
| Proud | Most of your recent list was finished, or nearly all of the last day's |
| Steady | A fair amount moved |
| Stuck | Little moved, or you sent no update |
| Reset | Next to nothing moved. He suggests one small step |
| Clean start | There's no history for the last few days |

| Night | When |
|---|---|
| Glowing | You finished something today |
| Gentle | You sent an update, but nothing was finished |
| Quiet | You sent no update |

**What they keep track of:** tasks that stay on your list with no progress, deadlines you push back more than once, overdue tasks, days without an update, regular tasks missed more than once, and easier tasks finished while a high-priority one waits. Tasks you're waiting on others for never count against you. These come from recorded facts, not AI guesses. They're stored with each manager's tasks for 60 days.

The last day counts for more than half of the mood, and the four listed days before it make up the rest. The limits are at the top of `habits.py`, the stand-in lines are in `voice.py`, and the main manager's designs are in `layout.py`. To see every version with made-up tasks, run this and open `data\samples\emails.html`:
```powershell
.\.venv\Scripts\python.exe tests\preview_moods.py
```

## The board on your phone
The board is updated after every run: the morning emails, each reply read during the day, tasks you add with `agent.py add`, and the night run. It's at https://annesther.github.io/personal-manager/ and stays locked until you type your passphrase.

To put it on your home screen like an app:
- **iPhone:** open it in Safari, tap Share, then **Add to Home Screen**.
- **Android:** open it in Chrome, tap the menu, then **Add to Home screen** or **Install app**.

It opens full screen with its own icon (a gold moon over pines). Without signal it shows the last board it loaded, still locked. Your passphrase is never stored. The icon is drawn in `art.py`, and the app files are in `pwa\`.

**Staying up to date.** Opening the app always loads the newest board. If you leave it open, it checks for a newer one when you come back to it and every 15 minutes, and switches over without asking for your passphrase again. It keeps the passphrase in memory only while the app is open. **Refresh**, at the top right, checks straight away.

**Getting around.** On a phone, tap **Menu** at the top left to open the list of managers, with how many tasks each has open. Tap one, or tap outside the list, to close it. On a wide screen the list stays open down the left side.

**Activity.** The last item in the menu is a log of everything that happened, newest first, with the time: tasks added, finished or changed, everything tracked, anything that couldn't be recorded (and why), and each run. Each entry says which manager and where it came from (your reply, your inbox digest, or `agent.py add`). Filter it by kind or manager, or search it. The log started on 21 Dec 2026, so older tasks only have the date they were added.

## Where things are
| What | Where |
|---|---|
| Each manager's tasks | `data\managers\work.json` and so on, with the last 30 versions of each in `data\managers\backups` |
| The main manager's records | `data\office.json` |
| The board on this PC, not locked | `data\dashboard.html` |
| Log, without task text | `data\agent.log` |
| Settings | `config.toml`, `managers.toml`, `trackers.toml` and `profile.toml` (yours stay on this PC; `examples\` has placeholder copies) |

`agent.py show` lists your tasks in PowerShell. `agent.py morning --force` or `evening --force` sends those emails again.

## Privacy
- The public page is encrypted on this PC before it's uploaded. Anyone can download the locked file, so use a long passphrase.
- Your GitHub username, and the times the page was updated, are public.
- Each publish replaces everything in the website repository. Don't keep anything else there; the program refuses to publish over files it didn't put there.
- The task managers can't delete or move your email. Only Inbox can, and only after you reply to his digest.
- The weather request sends only your town's rough position to Open-Meteo, never your name, tasks or clothes.
- The website never shows anything from your inbox, except tasks you approved, which become normal tasks.

## Notes in your chat
Each time your board on GitHub Pages is updated, a short note goes to a Mattermost (or Slack) channel. It only says the board was updated, never your tasks. Put the channel's incoming webhook in `config.toml` under `[notify]`, and keep it private, because anyone who has it can post to that channel. Set `webhook = ""` to turn the notes off.

## If something goes wrong
- **No email or update:** you must be signed in to Windows; a locked screen is fine. If the PC was off, the run happens after you sign in. Check `data\agent.log`.
- **Website not updating:** run `agent.py publish` to see the problem. It can also open the GitHub sign-in window, which scheduled runs can't.
- **Forgotten passphrase:** run `agent.py setup`, choose a new one, then `agent.py publish`.
- **Restore an older list:** copy a file from `data\managers\backups` over that manager's file in `data\managers`.
- **Stop using it:** run `install_tasks.ps1 -Remove`, then `agent.py forget`, and delete the GitHub repository. To keep only the inbox digest, then run `install_tasks.ps1` in `..\email-agent`.

## Tests
```powershell
.\.venv\Scripts\python.exe tests\test_agent.py
.\.venv\Scripts\python.exe tests\test_inbox.py
```
`tests\day_rehearsal.py` runs a whole day, Inbox included, with the real model and a pretend mailbox.
`tests\team_check.py` tries mixed replies on the real model, and `tests\model_check.py` tries harder ones on a single manager. Each takes several minutes or more.
