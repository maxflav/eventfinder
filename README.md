# Bay Area Family Events Notifier

Automated weekly discovery of family-friendly events in the San Francisco Bay Area with Telegram notifications. Designed for parents of young children who want to stay on top of local activities without spending hours searching.

## Features

- **Multi-source event discovery**: Pulls from Eventbrite, Ticketmaster, FunCheapSF, library calendars, and more
- **AI-powered relevance scoring**: Uses Claude or OpenAI to rank events based on your family profile
- **Urgent ticket alerts**: Instant notification for events that sell out fast
- **Weekly digest**: Curated list of the best events for the upcoming week, delivered Sunday mornings
- **Smart availability matching**: Factors in daycare schedules, nap times, etc.
- **Deduplication**: Smart matching to avoid seeing the same event from multiple sources

## Quick Start

### 1. Get Your API Keys

| Service | Required | Purpose | Get it at |
|---------|----------|---------|-----------|
| **Anthropic** | Yes* | Event scoring & extraction | [console.anthropic.com](https://console.anthropic.com/settings/keys) |
| **OpenAI** | Yes* | Alternative to Anthropic | [platform.openai.com/api-keys](https://platform.openai.com/api-keys) |
| **Telegram Bot** | Yes | Notifications | Message `@BotFather` on Telegram |

*Only one LLM provider required. Anthropic (Claude) recommended.

Optional (for better event coverage):
- **Eventbrite**: [eventbrite.com/platform/api-keys](https://www.eventbrite.com/platform/api-keys)
- **Ticketmaster**: [developer.ticketmaster.com](https://developer.ticketmaster.com/)
- **Google Custom Search**: [console.cloud.google.com](https://console.cloud.google.com/apis/credentials)

### 2. Set Up Telegram Bot

1. Open Telegram and search for `@BotFather`
2. Send `/newbot` and follow the prompts
3. Copy the bot token (looks like `123456789:ABCdefGHI...`)
4. Start a chat with your new bot (important!)
5. Get your chat ID:
   - Send any message to your bot
   - Visit `https://api.telegram.org/bot<TOKEN>/getUpdates`
   - Find your chat ID in the response

### 3. Configure Your Profile

Edit `.env` with your details:

```bash
# LLM Provider (anthropic or openai)
LLM_PROVIDER=anthropic
ANTHROPIC_API_KEY=sk-ant-...

# Telegram
TELEGRAM_BOT_TOKEN=123456789:ABC...
TELEGRAM_CHAT_ID=987654321

# Your location (San Francisco default)
HOME_LAT=37.7749
HOME_LON=-122.4194
RADIUS_MILES=25

# Child's birthday (age calculated automatically)
CHILD_BIRTHDAY=2023-08-15

# Your availability (JSON format)
# Example: Daycare until 5pm weekdays, nap 12-2pm weekends
AVAILABILITY={"weekdays": ["17:00-19:30"], "weekends": ["09:00-11:30", "14:30-18:00"]}
```

### 4. Local Test

```bash
cd eventfinder
python3 -m venv venv && source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
# Edit .env with your keys
python main.py init
python main.py test    # Verify Telegram + show your profile
python main.py run     # Run event collection
```

### 5. Deploy to DigitalOcean

**One-command deploy** (after configuring `.env`):

```bash
# Add your server to .env
DEPLOY_HOST=xxx.xxx.xxx.xxx
DEPLOY_USER=root
DEPLOY_SSH_KEY=~/.ssh/id_rsa

# Deploy!
python main.py deploy
```

Then SSH into your server and:
1. Edit `/opt/eventfinder/.env` with your API keys
2. Run `cd /opt/eventfinder && ./venv/bin/python main.py test`
3. Set up the weekly cron job (see below)

## Configuration

### Availability Format

The `AVAILABILITY` setting uses JSON to specify when you're available for events:

```bash
# Example: Available after work on weekdays, mornings and afternoons on weekends
AVAILABILITY={"weekdays": ["17:00-19:30"], "weekends": ["09:00-11:30", "14:30-18:00"]}

# Example: Only weekends, avoiding nap time (12-2)
AVAILABILITY={"weekdays": [], "weekends": ["09:00-11:30", "14:30-17:00"]}

# Example: Flexible (no restrictions)
AVAILABILITY={"weekdays": ["09:00-21:00"], "weekends": ["09:00-21:00"]}
```

### LLM Provider

Choose between Anthropic (Claude) or OpenAI:

```bash
# Use Claude (recommended - often better reasoning)
LLM_PROVIDER=anthropic
ANTHROPIC_API_KEY=sk-ant-...

# Or use OpenAI
LLM_PROVIDER=openai
OPENAI_API_KEY=sk-...
```

## Usage

### Commands

```bash
# Run full pipeline (collect, score, save, send alerts)
python main.py run

# Collect events without sending alerts
python main.py collect

# Send weekly digest immediately
python main.py digest

# Test configuration and show profile
python main.py test

# Deploy to configured server
python main.py deploy

# Initialize database
python main.py init
```

### Weekly Cron Job

On your server, add to crontab (`crontab -e`):

```bash
# Run weekly on Sunday at 7 AM Pacific
0 7 * * 0 cd /opt/eventfinder && ./venv/bin/python main.py run && ./venv/bin/python main.py digest
```

Or use the built-in scheduler (runs as a daemon):

```bash
# Using systemd
sudo systemctl start eventfinder
sudo systemctl enable eventfinder
```

## How It Works

1. **Collection**: Pulls events from APIs and web scraping (weekly)
2. **Extraction**: Uses AI to extract structured data from unstructured content
3. **Scoring**: AI ranks events based on your family profile, child's age, availability
4. **Urgency Detection**: Flags events that sell out fast (baby raves, small venues, etc.)
5. **Notification**:
   - Immediate alerts for urgent events
   - Weekly digest on Sunday morning

## Cost Estimates

- **Anthropic/OpenAI**: ~$0.50-2.00/month (using fast models)
- **DigitalOcean**: $4-6/month (smallest droplet)
- **Other APIs**: Free tiers usually sufficient

## Project Structure

```
eventfinder/
├── main.py              # Entry point & CLI
├── config.py            # Configuration
├── collectors/          # Event sources
├── services/            # Core logic
│   ├── llm.py          # LLM abstraction (Claude/OpenAI)
│   ├── scorer.py       # Relevance scoring
│   ├── urgency.py      # Ticket alerts
│   └── notifier.py     # Telegram
├── models/             # Database
└── scripts/            # Deployment
```

## Troubleshooting

### No events found
- Check your LLM API key is set correctly
- The web scraper works without any API keys
- Add optional API keys for better coverage

### Telegram not working
- Verify bot token is correct
- Make sure you've sent a message to your bot first
- Check chat ID is correct (should be a number)
- Run `python main.py test`

### Events not relevant
- Check `CHILD_BIRTHDAY` is set correctly
- Adjust `AVAILABILITY` to match your schedule
- The system heavily weights age-appropriate events

## License

MIT License - Use freely for personal projects.
