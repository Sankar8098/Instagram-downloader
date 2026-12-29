import asyncio
from datetime import datetime
from aiohttp import web
from pyrogram import Client, idle
import config
from database import db_manager

app = Client(
    "insta_downloader_bot",
    api_id=config.API_ID,
    api_hash=config.API_HASH,
    bot_token=config.BOT_TOKEN,
    plugins=dict(root="plugins"),
)

routes = web.RouteTableDef()

@routes.get("/", allow_head=True)
async def root_route(request):
    return web.Response(
        text="<h3 align='center'><b>Instagram Downloader Bot is Running</b></h3>",
        content_type="text/html",
    )


@routes.get("/health")
async def health_check(request):
    return web.json_response({"status": "ok", "timestamp": datetime.now().isoformat()})


async def start_web_server():
    web_app = web.Application()
    web_app.add_routes(routes)
    runner = web.AppRunner(web_app)
    await runner.setup()
    try:
        await web.TCPSite(runner, "0.0.0.0", config.PORT).start()
        print(f"✅ Web server started on port {config.PORT}")
    except Exception as e:
        print(f"❌ Web server error: {e}")
    return runner


def validate_config() -> bool:
    if not config.BOT_TOKEN:
        print("❌ CRITICAL: BOT_TOKEN not set!")
        print("   Set it in Render Dashboard -> Environment Variables")
        return False

    if not config.API_ID or not config.API_HASH:
        print("❌ CRITICAL: API_ID / API_HASH not set!")
        print("   Kurigram needs these — get them free from https://my.telegram.org")
        return False

    return True


async def notify_owner_restart() -> None:
    text = (
        f"♻️ **{config.BOT_NAME} மீண்டும் இயங்குகிறது!**\n\n"
        f"**பதிப்பு:** {config.BOT_VERSION}\n"
        f"**நேரம்:** {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}"
    )
    try:
        await app.send_message(config.OWNER, text)
    except Exception as e:
        print(f"⚠️ Could not send restart notification to owner: {e}")


async def main():
    print("=" * 60)
    print("🚀 Starting Instagram Downloader Bot...")
    print("=" * 60)

    if not validate_config():
        return

    await app.start()
    config.BOT_NAME = f"@{app.me.username}" if app.me.username else app.me.first_name
    print("✅ Telegram bot started")

    await notify_owner_restart()

    await start_web_server()

    print("=" * 60)
    print(f"Bot Name: {config.BOT_NAME}")
    print(f"Version: {config.BOT_VERSION}")
    print(f"Port: {config.PORT}")
    print("=" * 60)
    await idle()
    await app.stop()
    db_manager.close()
    print("🛑 Bot stopped.")


if __name__ == "__main__":
    asyncio.run(main())
