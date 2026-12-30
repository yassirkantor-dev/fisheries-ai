import asyncio
import logging
import os

import discord
import requests
from discord import app_commands
from discord.ext import commands, tasks

API = os.getenv("STATINTEL_API_URL", "http://statintel-api:8787").rstrip("/")
BOT_TOKEN = os.getenv("DISCORD_BOT_TOKEN", "")
SERVICE_TOKEN = os.getenv("DISCORD_SERVICE_TOKEN", "")
GUILD_ID = os.getenv("DISCORD_GUILD_ID", "")
FORUM_CHANNEL_ID = os.getenv("DISCORD_FORUM_CHANNEL_ID", "")
logger = logging.getLogger("fisheries.discord")


async def call_api(interaction, path, payload):
    if not interaction.response.is_done():
        await interaction.response.defer()
    try:
        response = await asyncio.to_thread(
            requests.post,
            API + path,
            headers={"Authorization": f"Bearer {SERVICE_TOKEN}"},
            json={
                "discord_user_id": str(interaction.user.id),
                **payload,
            },
            timeout=(
                300
                if path.endswith("/search")
                else 180
                if path.endswith("/analyze")
                else 20
            ),
        )
        response.raise_for_status()
        return response.json()
    except requests.HTTPError as exc:
        try:
            detail = response.json().get("detail", "Permintaan ditolak")
        except ValueError:
            detail = "Permintaan ditolak"
        await interaction.followup.send(f"Tidak dapat memproses: {detail}", ephemeral=True)
    except requests.RequestException:
        logger.exception("Discord command API request failed")
        await interaction.followup.send(
            "Layanan data sedang tidak tersedia. Coba kembali nanti.",
            ephemeral=True,
        )
    return None


class FisheriesBot(commands.Bot):
    def __init__(self):
        super().__init__(
            command_prefix=commands.when_mentioned,
            intents=discord.Intents(
                guilds=True,
                guild_messages=True,
                message_content=True,
            ),
        )

    async def setup_hook(self):
        if GUILD_ID:
            guild = discord.Object(id=int(GUILD_ID))
            self.tree.copy_global_to(guild=guild)
            await self.tree.sync(guild=guild)
        else:
            await self.tree.sync()
        if FORUM_CHANNEL_ID:
            self.forum_bridge.start()

    @tasks.loop(seconds=15)
    async def forum_bridge(self):
        if not FORUM_CHANNEL_ID or not SERVICE_TOKEN:
            return
        channel = self.get_channel(int(FORUM_CHANNEL_ID))
        if channel is None:
            channel = await self.fetch_channel(int(FORUM_CHANNEL_ID))
        try:
            response = await asyncio.to_thread(
                requests.get,
                API + "/public/forum/discord/outbound",
                headers={"Authorization": f"Bearer {SERVICE_TOKEN}"},
                timeout=20,
            )
            response.raise_for_status()
            payload = response.json()
        except (requests.RequestException, ValueError):
            logger.exception("Failed to poll fisheries forum bridge")
            return

        allowed_mentions = discord.AllowedMentions.none()
        for thread in payload.get("threads", []):
            content = (
                "**Topik baru — Forum Fisheries Intelligence**\n"
                f"**Judul:** {thread['title']}\n"
                f"**Penulis:** {thread['author_name']}\n"
                f"{thread['body'][:1900]}"
            )
            sent = await channel.send(
                content,
                allowed_mentions=allowed_mentions,
            )
            await asyncio.to_thread(
                requests.post,
                API + "/public/forum/discord/mark",
                headers={"Authorization": f"Bearer {SERVICE_TOKEN}"},
                json={
                    "kind": "thread",
                    "id": thread["id"],
                    "discord_message_id": str(sent.id),
                },
                timeout=20,
            )

        for reply in payload.get("replies", []):
            content = (
                f"**Balasan — {reply['author_name']}**\n"
                f"{reply['body'][:1900]}"
            )
            reference = None
            parent_id = reply.get("parent_discord_message_id")
            if parent_id:
                reference = discord.MessageReference(
                    message_id=int(parent_id),
                    channel_id=int(FORUM_CHANNEL_ID),
                    guild_id=int(GUILD_ID) if GUILD_ID else None,
                    fail_if_not_exists=False,
                )
            sent = await channel.send(
                content,
                reference=reference,
                allowed_mentions=allowed_mentions,
            )
            await asyncio.to_thread(
                requests.post,
                API + "/public/forum/discord/mark",
                headers={"Authorization": f"Bearer {SERVICE_TOKEN}"},
                json={
                    "kind": "reply",
                    "id": reply["id"],
                    "discord_message_id": str(sent.id),
                },
                timeout=20,
            )


bot = FisheriesBot()


@bot.event
async def on_message(message: discord.Message):
    if message.author.bot:
        return
    if not FORUM_CHANNEL_ID:
        return
    if str(message.channel.id) != str(FORUM_CHANNEL_ID):
        await bot.process_commands(message)
        return
    if not message.content.strip():
        await bot.process_commands(message)
        return

    title = "Discord: " + (
        message.channel.name[:120]
        if hasattr(message.channel, "name")
        else "Diskusi Perikanan"
    )
    payload = {
        "title": title,
        "author_name": str(message.author.display_name).strip()[:80],
        "body": str(message.content).strip()[:3000],
    }
    try:
        response = await asyncio.to_thread(
            requests.post,
            API + (
                "/public/forum/discord/import-reply"
                if message.reference and message.reference.message_id
                else "/public/forum/discord/import"
            ),
            headers={
                "Authorization": f"Bearer {SERVICE_TOKEN}",
                "X-Discord-Message-ID": str(message.id),
                "X-Discord-Reference-ID": str(
                    message.reference.message_id
                ) if message.reference and message.reference.message_id else "",
            },
            json=payload,
            timeout=20,
        )
        response.raise_for_status()
    except requests.RequestException:
        logger.exception("Failed to bridge Discord forum message")
    await bot.process_commands(message)


@bot.tree.command(name="ringkasan", description="Lihat jumlah dataset dan baris data")
async def summary(interaction: discord.Interaction):
    result = await call_api(interaction, "/discord/summary", {})
    if result:
        embed = discord.Embed(
            title="🌊 Fisheries AI Indonesia",
            description="Ringkasan database statistik perikanan",
            color=discord.Color.teal(),
        )
        embed.add_field(
            name="Dataset", value=f"**{result['datasets']:,}**", inline=True
        )
        embed.add_field(
            name="Baris tersimpan",
            value=f"**{result['records']:,}**",
            inline=True,
        )
        await interaction.followup.send(embed=embed)


@bot.tree.command(name="dataset", description="Lihat dataset terbaru")
async def datasets(interaction: discord.Interaction):
    rows = await call_api(interaction, "/discord/datasets", {})
    if rows is None:
        return
    if not rows:
        await interaction.followup.send("Belum ada dataset.")
        return
    embed = discord.Embed(
        title="🐟 Katalog Data Perikanan",
        description="Dataset terbaru di database Fisheries AI",
        color=discord.Color.blue(),
    )
    for row in rows[:10]:
        embed.add_field(
            name=f"#{row[0]} {row[1]}"[:256],
            value=f"Status: **{row[3]}** · Baris: **{row[4] or 0:,}** · Format: {row[2] or '—'}",
            inline=False,
        )
    await interaction.followup.send(embed=embed)


@bot.tree.command(
    name="tangkap",
    description="Lihat data dan tren produksi perikanan tangkap Indonesia",
)
async def capture(interaction: discord.Interaction):
    result = await call_api(interaction, "/discord/capture", {})
    if not result:
        return
    observations = result["observations"]
    embed = discord.Embed(
        title="🎣 Perikanan Tangkap Indonesia",
        description=(
            f"Sumber: [{result['publisher']}]({result['source_url']})\n"
            f"Total periode tersimpan: {result['record_count']} tahun"
        ),
        color=discord.Color.teal(),
    )
    if observations:
        maximum = max(item["value"] for item in observations)
        table = ["`Tahun | Produksi (ton) | Tren`"]
        for item in observations:
            bar_length = round(12 * item["value"] / maximum) if maximum else 0
            table.append(
                f"`{item['year']} | {item['value']:,.0f} | {'▰' * bar_length or '▱'}`"
            )
        embed.add_field(
            name="Grafik tren 10 tahun terbaru",
            value="\n".join(table)[:1024],
            inline=False,
        )
        embed.set_footer(
            text="Data observasi World Bank • nilai kosong tidak ditampilkan"
        )
    else:
        embed.description += "\nBelum ada nilai produksi numerik yang tersedia."
    await interaction.followup.send(embed=embed)


@bot.tree.command(
    name="cari",
    description="Cari data World Bank Indonesia dan simpan dataset baru",
)
@app_commands.describe(
    kata_kunci="Kata kunci, misalnya capture fisheries",
    jumlah="Maksimum dataset yang dicari dan diimpor",
)
async def search(
    interaction: discord.Interaction,
    kata_kunci: str,
    jumlah: app_commands.Range[int, 1, 10] = 5,
):
    result = await call_api(
        interaction,
        "/discord/search",
        {"query": kata_kunci, "limit": jumlah},
    )
    if not result:
        return

    embed = discord.Embed(
        title="🔎 Pencarian & penyimpanan dataset",
        description=(
            f"Ditemukan: **{result['discovered']}** · "
            f"Diimpor: **{result['imported']}** · "
            f"Sudah tersimpan: **{result['already_stored']}** · "
            f"Tanpa data Indonesia: **{result['no_data']}**"
        ),
        color=discord.Color.green(),
    )
    for item in result["imports"][:8]:
        embed.add_field(
            name=f"#{item['dataset_id']} {item['title']}"[:256],
            value=f"{item['status']} · {item['records']:,} baris",
            inline=False,
        )
    await interaction.followup.send(embed=embed)


@bot.tree.command(name="tanya", description="Tanya AI tentang data perikanan")
@app_commands.describe(
    pertanyaan="Pertanyaan analisis, maksimal 1000 karakter",
    dataset_id="ID dataset untuk konteks, opsional",
)
async def ask(
    interaction: discord.Interaction,
    pertanyaan: str,
    dataset_id: int | None = None,
):
    result = await call_api(
        interaction,
        "/discord/analyze",
        {"prompt": pertanyaan, "dataset_id": dataset_id},
    )
    if result:
        answer = result["analysis"]
        if len(answer) > 1900:
            answer = answer[:1897] + "..."
        await interaction.followup.send(answer)


@bot.tree.command(name="monitor", description="Pantau eksekusi agent (administrator)")
async def monitor(interaction: discord.Interaction):
    rows = await call_api(interaction, "/discord/monitor", {})
    if rows is None:
        return
    if not rows:
        await interaction.followup.send("Belum ada eksekusi agent.")
        return
    lines = [
        f"#{row[0]} {row[1]} / {row[2]}: **{row[3]}**"
        for row in rows
    ]
    await interaction.followup.send("\n".join(lines)[:1900])


if __name__ == "__main__":
    if not BOT_TOKEN:
        raise RuntimeError("DISCORD_BOT_TOKEN is required to start the bot")
    if len(SERVICE_TOKEN) < 32:
        raise RuntimeError("DISCORD_SERVICE_TOKEN must contain at least 32 characters")
    if not GUILD_ID:
        raise RuntimeError("DISCORD_GUILD_ID is required to sync the bot commands")
    logging.basicConfig(level=logging.INFO)
    bot.run(BOT_TOKEN)
