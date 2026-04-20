"""handlers.py
Semua handler command & message untuk satpam-ai (python-telegram-bot v22 async).
"""

import datetime
import logging
from telegram import Update, ChatPermissions
from telegram.ext import ContextTypes
from telegram.constants import ChatMemberStatus, ParseMode

from db import (
    get_group_config, set_group_config,
    add_warning, get_warnings, remove_warning, clear_warnings,
    add_ban_record, was_username_warned, mark_username_warned,
)
from ai import analyze_message

logger = logging.getLogger(__name__)


def _format_user(u) -> str:
    """Format user untuk display."""
    if not u:
        return "(unknown)"
    name = (u.full_name or "").strip() or (u.first_name or "")
    if u.username:
        return f"{name} (@{u.username})"
    return f"{name} (no-username)"


async def _is_admin(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    """Cek apakah sender adalah admin/owner."""
    if not update.effective_chat or not update.effective_user:
        return False
    try:
        member = await context.bot.get_chat_member(
            update.effective_chat.id, update.effective_user.id
        )
        return member.status in (ChatMemberStatus.ADMINISTRATOR, ChatMemberStatus.OWNER)
    except Exception:
        return False


async def _is_bot_admin(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    """Cek apakah bot punya hak admin di grup."""
    if not update.effective_chat:
        return False
    try:
        me = await context.bot.get_chat_member(
            update.effective_chat.id, context.bot.id
        )
        return me.status in (ChatMemberStatus.ADMINISTRATOR, ChatMemberStatus.OWNER)
    except Exception:
        return False


def _get_target(update: Update) -> int | None:
    """Ambil user_id target dari reply atau text_mention."""
    msg = update.effective_message
    if not msg:
        return None
    if msg.reply_to_message and msg.reply_to_message.from_user:
        return msg.reply_to_message.from_user.id
    if msg.entities:
        for ent in msg.entities:
            if ent.type == "text_mention" and ent.user:
                return ent.user.id
    return None


def _extract_reason(text: str) -> str:
    """Ambil reason setelah command."""
    parts = text.split(maxsplit=2)
    return parts[2].strip() if len(parts) >= 3 else ""


async def _log_action(context: ContextTypes.DEFAULT_TYPE, group_id: int, text: str):
    """Kirim log ke channel log (kalau diset)."""
    try:
        cfg = await get_group_config(group_id)
        log_channel_id = cfg.get("log_channel_id") or 0
        if not log_channel_id:
            return
        await context.bot.send_message(chat_id=log_channel_id, text=text)
    except Exception as e:
        logger.warning(f"Log action failed: {e}")


async def _safe_reply(msg, text: str, **kwargs):
    """Reply dengan fallback: coba HTML dulu, kalau gagal plain text."""
    try:
        await msg.reply_text(text, parse_mode=ParseMode.HTML, **kwargs)
    except Exception:
        # Strip HTML tags dan kirim plain
        import re
        clean = re.sub(r"<[^>]+>", "", text)
        try:
            await msg.reply_text(clean, **kwargs)
        except Exception as e:
            logger.error(f"Failed to reply: {e}")


# === Basic commands ===

async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await _safe_reply(
        update.effective_message,
        "🛡 <b>Satpam-AI aktif!</b>\n\n"
        "Ketik /help untuk daftar perintah.\n"
        "Catatan: perintah moderasi hanya untuk admin."
    )


async def cmd_help(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await _safe_reply(
        update.effective_message,
        "🛡 <b>Perintah Satpam-AI</b>\n\n"
        "<b>Admin:</b>\n"
        "• /warn (reply) [alasan] - Beri warning\n"
        "• /unwarn (reply) - Hapus 1 warning\n"
        "• /warnings (reply) - Cek warning user\n"
        "• /mute (reply) &lt;menit&gt; - Mute sementara\n"
        "• /unmute (reply) - Unmute user\n"
        "• /ban (reply) [alasan] - Ban permanent\n"
        "• /unban (reply) - Unban user\n"
        "• /kick (reply) - Kick dari grup\n\n"
        "<b>Config:</b>\n"
        "• /setwarn &lt;angka&gt; - Set batas warning\n"
        "• /toggleusername - Toggle wajib username\n"
        "• /toggleai - Toggle moderasi AI (semua)\n"
        "• /toggle &lt;kategori&gt; - Toggle per kategori\n"
        "  (spam / toxic / sara / promo)\n"
        "• /setlog &lt;channel_id&gt; - Set channel log\n"
        "• /settings - Lihat config grup\n\n"
        "💡 Untuk target user, reply ke pesan user."
    )


# === Settings commands ===

async def cmd_settings(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.effective_chat:
        return
    cfg = await get_group_config(update.effective_chat.id)
    username_status = "✅ ON" if cfg["enforce_username"] else "❌ OFF"
    ai_status = "✅ ON" if cfg["ai_enabled"] else "❌ OFF"
    spam_status = "✅" if cfg["filter_spam"] else "❌"
    toxic_status = "✅" if cfg["filter_toxic"] else "❌"
    sara_status = "✅" if cfg["filter_sara"] else "❌"
    promo_status = "✅" if cfg["filter_promo"] else "❌"
    log_ch = cfg["log_channel_id"] or "belum diset"
    await _safe_reply(
        update.effective_message,
        f"⚙️ <b>Settings grup:</b>\n\n"
        f"• Warn limit: {cfg['warn_limit']}\n"
        f"• Enforce username: {username_status}\n"
        f"• AI moderation: {ai_status}\n"
        f"  - Spam: {spam_status}\n"
        f"  - Toxic: {toxic_status}\n"
        f"  - SARA: {sara_status}\n"
        f"  - Promo: {promo_status}\n"
        f"• Log channel: {log_ch}"
    )


async def cmd_toggle(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Toggle filter per kategori: /toggle spam|toxic|sara|promo"""
    if not await _is_admin(update, context):
        return
    gid = update.effective_chat.id

    categories = {"spam": "filter_spam", "toxic": "filter_toxic", "sara": "filter_sara", "promo": "filter_promo"}

    if not context.args:
        await _safe_reply(
            update.effective_message,
            "Usage: /toggle &lt;kategori&gt;\n"
            "Kategori: spam, toxic, sara, promo\n\n"
            "Contoh: /toggle promo"
        )
        return

    cat = context.args[0].lower()
    if cat not in categories:
        await _safe_reply(
            update.effective_message,
            f"Kategori '{cat}' tidak dikenal.\n"
            "Pilih: spam, toxic, sara, promo"
        )
        return

    cfg = await get_group_config(gid)
    col = categories[cat]
    new_val = not cfg[col]
    await set_group_config(gid, **{col: 1 if new_val else 0})
    status = "✅ ON" if new_val else "❌ OFF"
    await _safe_reply(update.effective_message, f"Filter {cat}: {status}")


async def cmd_setwarn(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await _is_admin(update, context):
        return
    if not context.args:
        await _safe_reply(update.effective_message, "Usage: /setwarn &lt;angka&gt; (1-20)")
        return
    try:
        n = int(context.args[0])
        if not 1 <= n <= 20:
            raise ValueError
    except (ValueError, IndexError):
        await _safe_reply(update.effective_message, "Angka tidak valid. Range 1-20.")
        return
    await set_group_config(update.effective_chat.id, warn_limit=n)
    await _safe_reply(update.effective_message, f"✅ Warn limit diset ke {n}.")


async def cmd_toggleusername(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await _is_admin(update, context):
        return
    gid = update.effective_chat.id
    cfg = await get_group_config(gid)
    newv = not cfg["enforce_username"]
    await set_group_config(gid, enforce_username=1 if newv else 0)
    status = "✅ ON" if newv else "❌ OFF"
    await _safe_reply(update.effective_message, f"Enforce username: {status}")


async def cmd_toggleai(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await _is_admin(update, context):
        return
    gid = update.effective_chat.id
    cfg = await get_group_config(gid)
    newv = not cfg["ai_enabled"]
    await set_group_config(gid, ai_enabled=1 if newv else 0)
    status = "✅ ON" if newv else "❌ OFF"
    await _safe_reply(update.effective_message, f"AI moderation: {status}")


async def cmd_setlog(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await _is_admin(update, context):
        return
    if not context.args:
        await _safe_reply(
            update.effective_message,
            "Usage: /setlog &lt;channel_id&gt;\nContoh: /setlog -100xxxxxxxxxx"
        )
        return
    try:
        cid = int(context.args[0])
    except (ValueError, IndexError):
        await _safe_reply(update.effective_message, "channel_id harus angka (biasanya negatif).")
        return
    await set_group_config(update.effective_chat.id, log_channel_id=cid)
    await _safe_reply(update.effective_message, f"✅ Log channel diset ke {cid}")


# === Moderation commands ===

async def cmd_warn(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await _is_admin(update, context):
        return
    gid = update.effective_chat.id
    target_id = _get_target(update)
    if not target_id:
        await _safe_reply(update.effective_message, "Reply ke pesan user lalu /warn [alasan].")
        return

    reason = _extract_reason(update.effective_message.text or "")
    warned_by = update.effective_user.id

    total = await add_warning(gid, target_id, reason, warned_by)
    cfg = await get_group_config(gid)
    limit = cfg["warn_limit"]

    await _safe_reply(update.effective_message, f"⚠️ Warning ditambah. Total: {total}/{limit}.")
    await _log_action(context, gid, f"[WARN] user={target_id} by={warned_by} reason={reason} total={total}/{limit}")

    if total >= limit:
        try:
            await context.bot.ban_chat_member(chat_id=gid, user_id=target_id)
            await add_ban_record(gid, target_id, f"Auto-ban: warn limit ({limit})", warned_by)
            await clear_warnings(gid, target_id)
            await _safe_reply(update.effective_message, "🚫 Warn limit tercapai. User di-ban.")
            await _log_action(context, gid, f"[AUTO-BAN] user={target_id} warn limit={limit}")
        except Exception as e:
            await _safe_reply(update.effective_message, f"Gagal ban: {e}")


async def cmd_unwarn(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await _is_admin(update, context):
        return
    target_id = _get_target(update)
    if not target_id:
        await _safe_reply(update.effective_message, "Reply ke pesan user lalu /unwarn")
        return
    left = await remove_warning(update.effective_chat.id, target_id)
    await _safe_reply(update.effective_message, f"✅ 1 warning dihapus. Sisa: {left}")


async def cmd_warnings(update: Update, context: ContextTypes.DEFAULT_TYPE):
    target_id = _get_target(update)
    if not target_id:
        await _safe_reply(update.effective_message, "Reply ke pesan user lalu /warnings")
        return
    warns = await get_warnings(update.effective_chat.id, target_id)
    if not warns:
        await _safe_reply(update.effective_message, "✅ Tidak ada warning.")
        return
    lines = [f"⚠️ <b>Warnings: {len(warns)}</b>"]
    for w in warns[:10]:
        reason = (w.get("reason") or "").strip() or "(no reason)"
        ts = w.get("timestamp", "?")
        lines.append(f"• {ts}: {reason}")
    if len(warns) > 10:
        lines.append(f"... +{len(warns) - 10} lagi")
    await _safe_reply(update.effective_message, "\n".join(lines))


async def cmd_mute(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await _is_admin(update, context):
        return
    gid = update.effective_chat.id
    target_id = _get_target(update)
    if not target_id:
        await _safe_reply(update.effective_message, "Reply ke pesan user lalu /mute &lt;menit&gt;")
        return
    if not context.args:
        await _safe_reply(update.effective_message, "Usage: /mute &lt;menit&gt;")
        return
    try:
        minutes = int(context.args[0])
        if not 1 <= minutes <= 43200:
            raise ValueError
    except (ValueError, IndexError):
        await _safe_reply(update.effective_message, "Durasi tidak valid. Range 1-43200 menit.")
        return

    until = datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(minutes=minutes)
    perms = ChatPermissions(can_send_messages=False)
    try:
        await context.bot.restrict_chat_member(gid, target_id, permissions=perms, until_date=until)
        await _safe_reply(update.effective_message, f"🔇 User di-mute {minutes} menit.")
        await _log_action(context, gid, f"[MUTE] user={target_id} by={update.effective_user.id} min={minutes}")
    except Exception as e:
        await _safe_reply(update.effective_message, f"Gagal mute: {e}")


async def cmd_unmute(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await _is_admin(update, context):
        return
    gid = update.effective_chat.id
    target_id = _get_target(update)
    if not target_id:
        await _safe_reply(update.effective_message, "Reply ke pesan user lalu /unmute")
        return
    perms = ChatPermissions(
        can_send_messages=True,
        can_send_audios=True,
        can_send_documents=True,
        can_send_photos=True,
        can_send_videos=True,
        can_send_video_notes=True,
        can_send_voice_notes=True,
        can_send_polls=True,
        can_send_other_messages=True,
        can_add_web_page_previews=True,
        can_invite_users=True,
    )
    try:
        await context.bot.restrict_chat_member(gid, target_id, permissions=perms)
        await _safe_reply(update.effective_message, "🔊 User di-unmute.")
        await _log_action(context, gid, f"[UNMUTE] user={target_id} by={update.effective_user.id}")
    except Exception as e:
        await _safe_reply(update.effective_message, f"Gagal unmute: {e}")


async def cmd_ban(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await _is_admin(update, context):
        return
    gid = update.effective_chat.id
    target_id = _get_target(update)
    if not target_id:
        await _safe_reply(update.effective_message, "Reply ke pesan user lalu /ban [alasan]")
        return
    reason = _extract_reason(update.effective_message.text or "")
    try:
        await context.bot.ban_chat_member(gid, target_id)
        await add_ban_record(gid, target_id, reason, update.effective_user.id)
        await clear_warnings(gid, target_id)
        await _safe_reply(update.effective_message, "🚫 User di-ban.")
        await _log_action(context, gid, f"[BAN] user={target_id} by={update.effective_user.id} reason={reason}")
    except Exception as e:
        await _safe_reply(update.effective_message, f"Gagal ban: {e}")


async def cmd_unban(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await _is_admin(update, context):
        return
    gid = update.effective_chat.id
    target_id = _get_target(update)
    if not target_id:
        await _safe_reply(update.effective_message, "Reply ke pesan user lalu /unban")
        return
    try:
        await context.bot.unban_chat_member(gid, target_id, only_if_banned=True)
        await _safe_reply(update.effective_message, "✅ User di-unban.")
        await _log_action(context, gid, f"[UNBAN] user={target_id} by={update.effective_user.id}")
    except Exception as e:
        await _safe_reply(update.effective_message, f"Gagal unban: {e}")


async def cmd_kick(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await _is_admin(update, context):
        return
    gid = update.effective_chat.id
    target_id = _get_target(update)
    if not target_id:
        await _safe_reply(update.effective_message, "Reply ke pesan user lalu /kick")
        return
    try:
        await context.bot.ban_chat_member(gid, target_id)
        await context.bot.unban_chat_member(gid, target_id)
        await _safe_reply(update.effective_message, "👢 User di-kick.")
        await _log_action(context, gid, f"[KICK] user={target_id} by={update.effective_user.id}")
    except Exception as e:
        await _safe_reply(update.effective_message, f"Gagal kick: {e}")


# === Message & member handlers ===

async def on_new_members(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle member baru masuk grup."""
    if not update.effective_chat or not update.message:
        return
    gid = update.effective_chat.id
    cfg = await get_group_config(gid)
    if not cfg.get("enforce_username"):
        return

    for m in update.message.new_chat_members:
        if m.is_bot:
            continue
        if not m.username:
            total = await add_warning(gid, m.id, "No username (auto-join)", warned_by=0)
            await mark_username_warned(gid, m.id)
            limit = cfg["warn_limit"]
            await _safe_reply(
                update.effective_message,
                f"{m.full_name}, wajib punya username Telegram ya. Warning {total}/{limit}."
            )
            await _log_action(context, gid, f"[AUTO-WARN join] user={m.id} no-username total={total}/{limit}")
            if total >= limit:
                try:
                    await context.bot.ban_chat_member(gid, m.id)
                    await add_ban_record(gid, m.id, "Auto-ban: no-username limit", banned_by=0)
                    await clear_warnings(gid, m.id)
                    await _log_action(context, gid, f"[AUTO-BAN join] user={m.id} no-username")
                except Exception:
                    pass


async def on_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle pesan biasa — enforce username + AI moderation."""
    if not update.effective_chat or not update.effective_message:
        return
    msg = update.effective_message
    if not msg.text or msg.text.startswith("/"):
        return

    user = update.effective_user
    if not user or user.is_bot:
        return

    gid = update.effective_chat.id
    cfg = await get_group_config(gid)

    # Enforce username: warn SEKALI aja, bukan tiap pesan
    if cfg.get("enforce_username") and not user.username:
        already_warned = await was_username_warned(gid, user.id)
        if not already_warned:
            total = await add_warning(gid, user.id, "No username (auto)", warned_by=0)
            await mark_username_warned(gid, user.id)
            limit = cfg["warn_limit"]
            await _safe_reply(msg, f"Wajib punya username Telegram ya. Warning {total}/{limit}.")
            await _log_action(context, gid, f"[AUTO-WARN msg] user={user.id} no-username total={total}/{limit}")
            if total >= limit:
                try:
                    await context.bot.ban_chat_member(gid, user.id)
                    await add_ban_record(gid, user.id, "Auto-ban: no-username limit", banned_by=0)
                    await clear_warnings(gid, user.id)
                    await _log_action(context, gid, f"[AUTO-BAN msg] user={user.id} no-username")
                except Exception:
                    pass
        return  # skip AI check untuk user tanpa username

    # AI moderation
    if not cfg.get("ai_enabled"):
        return

    result = await analyze_message(msg.text)
    confidence = float(result.get("confidence") or 0.0)
    # Cek per-kategori berdasarkan config
    flagged = False
    if result.get("is_spam") and cfg.get("filter_spam"):
        flagged = True
    if result.get("is_toxic") and cfg.get("filter_toxic"):
        flagged = True
    if result.get("is_sara") and cfg.get("filter_sara"):
        flagged = True
    if result.get("is_promo") and cfg.get("filter_promo"):
        flagged = True

    if flagged and confidence >= 0.6:
        reason = (result.get("reason") or "").strip() or "AI flagged"

        # Hapus pesan
        try:
            await msg.delete()
        except Exception:
            pass

        total = await add_warning(gid, user.id, f"AI: {reason}", warned_by=0)
        limit = cfg["warn_limit"]

        try:
            await context.bot.send_message(
                chat_id=gid,
                text=f"Pesan dari {_format_user(user)} dihapus. Warning {total}/{limit}.\nAlasan: {reason}"
            )
        except Exception:
            pass

        await _log_action(
            context, gid,
            f"[AI-WARN] user={user.id} conf={confidence} reason={reason} total={total}/{limit}"
        )

        if total >= limit:
            try:
                await context.bot.ban_chat_member(gid, user.id)
                await add_ban_record(gid, user.id, f"Auto-ban: AI warn limit ({limit})", banned_by=0)
                await clear_warnings(gid, user.id)
                await _log_action(context, gid, f"[AUTO-BAN AI] user={user.id}")
            except Exception:
                pass
