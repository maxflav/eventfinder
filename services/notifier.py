"""Telegram notification service."""

import logging
from datetime import datetime, timedelta
from typing import Optional
import json

from telegram import Bot
from telegram.constants import ParseMode
import asyncio

from config import Config, USER_PROFILE
from models import NotificationSent, get_session
from utils import format_price, calculate_distance_miles

logger = logging.getLogger(__name__)


class TelegramNotifier:
    """Send notifications via Telegram."""

    def __init__(self):
        self.bot_token = Config.TELEGRAM_BOT_TOKEN
        self.chat_id = Config.TELEGRAM_CHAT_ID
        self.bot = Bot(token=self.bot_token) if self.bot_token else None

    async def _send_message(self, text: str, parse_mode: str = ParseMode.HTML) -> Optional[str]:
        """Send a message via Telegram."""
        if not self.bot or not self.chat_id:
            logger.error("Telegram bot not configured")
            return None

        try:
            message = await self.bot.send_message(
                chat_id=self.chat_id,
                text=text,
                parse_mode=parse_mode,
                disable_web_page_preview=True
            )
            return str(message.message_id)
        except Exception as e:
            logger.error(f"Error sending Telegram message: {e}")
            return None

    def send_message(self, text: str) -> Optional[str]:
        """Synchronous wrapper for sending messages."""
        return asyncio.run(self._send_message(text))

    def send_urgent_alert(self, event: dict) -> bool:
        """
        Send an urgent alert for an event that needs early ticket purchase.

        Returns True if sent successfully.
        """
        # Format the alert message
        title = event.get("title", "Unknown Event")
        start_time = event.get("start_time")

        if start_time:
            if isinstance(start_time, str):
                from utils import parse_datetime
                start_time = parse_datetime(start_time)
            date_str = start_time.strftime("%A, %B %d at %I:%M %p") if start_time else "TBD"
            days_until = (start_time - datetime.now()).days if start_time else "?"
        else:
            date_str = "TBD"
            days_until = "?"

        venue = event.get("venue_name") or event.get("city") or "TBD"
        price = format_price(event.get("price"))
        ticket_url = event.get("ticket_url") or event.get("source_url")

        # Calculate distance if we have coordinates
        distance_str = ""
        if event.get("lat") and event.get("lon"):
            distance = calculate_distance_miles(
                USER_PROFILE["home_lat"],
                USER_PROFILE["home_lon"],
                event["lat"],
                event["lon"]
            )
            distance_str = f"\n📍 Distance: {distance:.1f} mi"

        message = f"""🎫 <b>TICKET ALERT!</b> 🎫

<b>{title}</b>

📅 {date_str}
⏰ {days_until} days away - Book soon!
📍 {venue}{distance_str}
💰 {price}

{f'🔗 <a href="{ticket_url}">Get Tickets</a>' if ticket_url else ''}

<i>This event may sell out! Consider booking in advance.</i>"""

        message_id = self.send_message(message)

        if message_id:
            # Record notification
            self._record_notification(event.get("id"), "alert", message_id)
            return True
        return False

    def send_weekly_digest(self, events: list[dict]) -> bool:
        """
        Send the weekly digest of upcoming events.

        Args:
            events: List of events for the next 7 days, sorted by relevance

        Returns True if sent successfully.
        """
        if not events:
            message = """📅 <b>Weekly Family Events Digest</b>

No highly relevant events found for this week. Check back next week!

<i>Tip: You can adjust your interests in the config file to see more events.</i>"""
            self.send_message(message)
            return True

        # Group events by day
        events_by_day = {}
        for event in events:
            start_time = event.get("start_time")
            if start_time:
                if isinstance(start_time, str):
                    from utils import parse_datetime
                    start_time = parse_datetime(start_time)
                if start_time:
                    day_key = start_time.strftime("%A, %B %d")
                    if day_key not in events_by_day:
                        events_by_day[day_key] = []
                    events_by_day[day_key].append(event)

        # Build digest message
        header = f"""📅 <b>Weekly Family Events Digest</b>
<i>Week of {datetime.now().strftime('%B %d, %Y')}</i>

Found {len(events)} events for you this week!

"""

        body_parts = []
        for day, day_events in events_by_day.items():
            day_section = f"\n<b>📆 {day}</b>\n"

            for event in day_events[:5]:  # Max 5 per day
                title = event.get("title", "Unknown")[:50]
                start_time = event.get("start_time")
                time_str = start_time.strftime("%I:%M %p") if start_time and hasattr(start_time, 'strftime') else ""
                venue = event.get("venue_name") or event.get("city") or ""
                price = format_price(event.get("price"))
                relevance = event.get("relevance", 0)
                url = event.get("ticket_url") or event.get("source_url")

                # Relevance indicator
                if relevance >= 80:
                    rel_emoji = "⭐"
                elif relevance >= 60:
                    rel_emoji = "✨"
                else:
                    rel_emoji = ""

                event_line = f"""
{rel_emoji} <b>{title}</b>
   🕐 {time_str} | 📍 {venue}
   💰 {price}
   {f'🔗 <a href="{url}">Details</a>' if url else ''}
"""
                day_section += event_line

            body_parts.append(day_section)

        # Combine message (Telegram has 4096 char limit)
        full_message = header + "\n".join(body_parts)

        # Truncate if too long
        if len(full_message) > 4000:
            full_message = full_message[:3900] + "\n\n<i>... and more events. Check your calendar!</i>"

        message_id = self.send_message(full_message)

        if message_id:
            # Record all events as notified in digest
            for event in events:
                self._record_notification(event.get("id"), "digest", message_id)
            return True
        return False

    def _record_notification(self, event_id: str, notification_type: str, message_id: str):
        """Record that a notification was sent."""
        if not event_id:
            return

        session = get_session()
        try:
            notification = NotificationSent(
                event_id=event_id,
                notification_type=notification_type,
                telegram_message_id=message_id
            )
            session.add(notification)
            session.commit()
        except Exception as e:
            logger.error(f"Error recording notification: {e}")
            session.rollback()
        finally:
            session.close()

    def send_test_message(self) -> bool:
        """Send a test message to verify configuration."""
        message = """🧪 <b>Test Message</b>

Bay Area Family Events Notifier is configured correctly!

You will receive:
• 🎫 Urgent alerts for events that sell out fast
• 📅 Weekly digest every Sunday at 8 AM

Happy event hunting! 🎉"""

        message_id = self.send_message(message)
        return message_id is not None
