# Optional: drive Smedverk from Telegram

Off by default. Nothing connects anywhere until you create the config file below. Not yet checked end to end: the listener answering `status` from a real chat.

## Turn it on (about 10 minutes)
1. In Telegram, message **@BotFather**, send `/newbot`, choose a name. It gives you a **token**.
2. Message **@userinfobot** to learn your numeric **user id**.
3. Create `~/.config/smedverk/telegram.json` and protect it:
   ```
   {"token": "123456:ABC...", "user_id": 123456789}
   ```
   `chmod 600 ~/.config/smedverk/telegram.json`
4. Run `smedverk listen` on your computer and leave it running. Message your bot.

## Use it
- `build Sort order | The user can sort by name or date. | Search, filters.` starts a feature (title | goal | out of scope).
- The bot sends a short summary and asks "yes or no" before anything is built.
- `status` and `cost` report progress and spend when the listener is free. It handles one request at a time, so these commands may not answer during a build. `help` lists commands.

## When does it pick up messages?
- Only while `smedverk listen` is running on an awake computer with internet. It asks Telegram every 30 seconds.
- If the computer is off or asleep, Telegram holds your message (about a day) and `listen` picks it up on the next start.
- Always-on use needs a machine that never sleeps (a small server or cloud machine).
- Teams is different: it must push each message to a public web address, so it needs an always-on server and IT approval. Not built.

## Safety
- Only your user id is ever read; everyone else is ignored.
- The bot polls Telegram from your computer, so no public server or open port is needed.
- Every build uses your quota. Check the rules that apply to your computer and quota before using a personal chat app for work.
- The token is a secret: keep it out of the repo (it lives under `~/.config`).
