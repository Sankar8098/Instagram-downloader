<h1 align="center">📥 Insta Downloader Bot</h1>

<p align="center">
  <b>Download public Instagram Reels and Posts right inside Telegram, in the highest quality available.</b>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white" alt="Python">
  <img src="https://img.shields.io/badge/Kurigram-Telegram-26A5E4?logo=telegram&logoColor=white" alt="Kurigram">
  <img src="https://img.shields.io/badge/MongoDB-Database-47A248?logo=mongodb&logoColor=white" alt="MongoDB">
  <img src="https://img.shields.io/badge/Docker-Ready-2496ED?logo=docker&logoColor=white" alt="Docker">
</p>

---

## ✨ Features

- 🎬 Reels, photos and videos
- 🗂 Multi-file posts (up to 20 files by default) with a photo and video count
- 📺 Best quality Instagram provides (Full HD when available)
- 📝 Stylish captions with creator, likes, comments and the original post caption
- 📊 Live progress bar with speed and ETA
- ⏳ Limit on simultaneous downloads to protect the server
- 🔐 Force subscribe support
- 👥 User stats and new user logs
- 📢 Broadcast to all users, with automatic removal of blocked and deleted accounts

## 🚀 Deploy

First clone the repo:

```bash
git clone https://github.com/Steve-Botz/Insta-Downloader-Bot
cd Insta-Downloader-Bot
```

### Docker (VPS)

Create a `.env` file with your variables, then run:

```bash
docker build -t insta-bot .
docker run -d --restart unless-stopped --env-file .env -p 10000:10000 insta-bot
```

Do not put quotes around values in `.env`, and never commit this file.

### Render

1. Fork this repo.
2. On Render, create a new **Web Service** and connect your fork.
3. Choose the **Docker** runtime 
4. Add the environment variables and deploy.

## ⚙️ Environment Variables

### Required

| Variable | Description |
|---|---|
| `API_ID` | From [my.telegram.org](https://my.telegram.org) |
| `API_HASH` | From [my.telegram.org](https://my.telegram.org) |
| `BOT_TOKEN` | From [@BotFather](https://t.me/BotFather) |
| `MONGODB_URI` | MongoDB connection string |

### Set these to your own values

The code has built-in defaults that belong to the original author.

| Variable | Description |
|---|---|
| `OWNER` | Your Telegram user ID |
| `LOG_CHANNEL` | Channel ID for new user logs |
| `AUTH_CHANNEL` | Force subscribe channel IDs, separated by spaces. The bot must be admin there |

### Optional

| Variable | Default | Description |
|---|---|---|
| `MAX_CONCURRENT` | `2` | Simultaneous downloads |
| `DOWNLOAD_TIMEOUT` | `300` | Timeout in seconds |
| `MAX_FILES` | `20` | Maximum files per link |
| `PORT` | `10000` | Web server port |
| `FSUB_PIC` | built-in image | Force subscribe picture |
| `SUCCESS_PIC` | built-in image | Picture shown after joining |

Bot name and support links can be changed in `config.py`.

## 🤖 Commands

| Command | Who | Description |
|---|---|---|
| `/start` | Everyone | Start the bot |
| `/stats` | Owner | Users, downloads and uptime |
| `/broadcast` | Owner | Reply to any message to send it to all users |
| `/restart` | Owner | Restart the bot |

To download, just send a Reel or Post link.

### 📢 Broadcast

1. Send the message (text, photo or video) to the bot.
2. Reply to it with `/broadcast`.

You get live progress and a final report. Users who blocked the bot and deleted accounts are removed from the database during the broadcast.

## ⚠️ Limitations

- Only public Reels and Posts are supported.
- Photo posts may sometimes fail because of Instagram restrictions.
- Files are limited to about 2 GB by Telegram.

Please download only content you have permission to use, and respect the creators.

## 💬 Support

- 📢 Updates: [@SteveBotz](https://t.me/SteveBotz)
- 🛠 Support: [@SteveBotzSupport](https://t.me/SteveBotzSupport)

---

<p align="center">⭐ Star this repo if you like it!<br><b>Made with ❤️ by Team SteveBotz</b></p>
