#!/usr/bin/env python3
"""
Bay Area Family Events Notifier

Main entry point for running the event discovery and notification system.
"""

import argparse
import logging
import subprocess
import sys
import os
from datetime import datetime, timedelta
from pathlib import Path

import schedule
import time

from config import Config, USER_PROFILE
from models import init_db, get_session, Event
from collectors import (
    EventbriteCollector,
    GoogleSearchCollector,
    WebScraperCollector,
    TicketmasterCollector,
)
from services import (
    EventNormalizer,
    RelevanceScorer,
    UrgencyDetector,
    TelegramNotifier,
    LLMEventExtractor,
)

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler("eventfinder.log"),
    ]
)
logger = logging.getLogger(__name__)


class EventFinderOrchestrator:
    """Main orchestrator for the event finding pipeline."""

    def __init__(self):
        self.normalizer = EventNormalizer()
        self.scorer = RelevanceScorer()
        self.urgency_detector = UrgencyDetector()
        self.notifier = TelegramNotifier()
        self.extractor = LLMEventExtractor()

        # Initialize collectors
        self.collectors = []

        # API collectors (if configured)
        if Config.EVENTBRITE_API_KEY:
            self.collectors.append(EventbriteCollector())

        if Config.TICKETMASTER_API_KEY:
            self.collectors.append(TicketmasterCollector())

        if Config.GOOGLE_API_KEY and Config.GOOGLE_SEARCH_ENGINE_ID:
            self.collectors.append(GoogleSearchCollector())

        # Web scraper always available
        self.collectors.append(WebScraperCollector())

        logger.info(f"Initialized with {len(self.collectors)} collectors")

    def run_collection(self) -> list[dict]:
        """Run all collectors and return raw events."""
        all_events = []

        for collector in self.collectors:
            try:
                logger.info(f"Running collector: {collector.name}")
                result = collector.collect()

                if result.success:
                    logger.info(f"{collector.name}: Found {result.event_count} events")
                    all_events.extend(result.events)
                else:
                    logger.warning(f"{collector.name}: {result.error_message}")

            except Exception as e:
                logger.error(f"Error in collector {collector.name}: {e}")

        return all_events

    def run_extraction(self, events: list[dict]) -> list[dict]:
        """Extract structured events from items that need LLM extraction."""
        needs_extraction = [e for e in events if e.get("needs_extraction")]
        already_structured = [e for e in events if not e.get("needs_extraction")]

        if needs_extraction:
            logger.info(f"Extracting events from {len(needs_extraction)} items")
            extracted = self.extractor.batch_extract(needs_extraction, max_items=15)
            already_structured.extend(extracted)

        return already_structured

    def run_pipeline(self, send_alerts: bool = True) -> dict:
        """
        Run the full event discovery pipeline.

        Returns summary of results.
        """
        logger.info("Starting event discovery pipeline...")

        # Step 1: Collect events
        raw_events = self.run_collection()
        logger.info(f"Collected {len(raw_events)} raw events")

        # Step 2: Extract from unstructured content
        events = self.run_extraction(raw_events)
        logger.info(f"After extraction: {len(events)} events")

        # Step 3: Normalize and deduplicate
        normalized = self.normalizer.normalize_and_dedupe(events)
        logger.info(f"After normalization: {len(normalized)} events")

        # Step 4: Score for relevance
        scored = self.scorer.score_events(normalized)
        logger.info(f"Scored {len(scored)} events")

        # Step 5: Detect urgency (including upcoming tickets)
        with_urgency = self.urgency_detector.detect_urgency(scored)
        urgent_count = len([e for e in with_urgency if e.get("urgent_ticket")])
        logger.info(f"Detected {urgent_count} urgent events")

        # Step 6: Save to database
        saved = self.normalizer.save_events(with_urgency)
        logger.info(f"Saved {saved} new events to database")

        # Step 7: Send urgent alerts
        alerts_sent = 0
        if send_alerts:
            new_urgent = self.urgency_detector.get_new_urgent_events(with_urgency)
            for event in new_urgent:
                if self.notifier.send_urgent_alert(event):
                    alerts_sent += 1
                    logger.info(f"Sent alert for: {event.get('title')}")

        return {
            "raw_events": len(raw_events),
            "extracted_events": len(events),
            "normalized_events": len(normalized),
            "saved_events": saved,
            "urgent_events": urgent_count,
            "alerts_sent": alerts_sent,
        }

    def send_weekly_digest(self) -> bool:
        """Compile and send the weekly digest."""
        logger.info("Compiling weekly digest...")

        session = get_session()
        try:
            # Get events for the next 7 days
            now = datetime.utcnow()
            week_end = now + timedelta(days=7)

            events = session.query(Event).filter(
                Event.start_time >= now,
                Event.start_time <= week_end,
                Event.relevance >= 50  # Only reasonably relevant events
            ).order_by(
                Event.relevance.desc()
            ).limit(20).all()

            event_dicts = [e.to_dict() for e in events]

            if self.notifier.send_weekly_digest(event_dicts):
                logger.info(f"Sent weekly digest with {len(event_dicts)} events")
                return True
            else:
                logger.error("Failed to send weekly digest")
                return False

        finally:
            session.close()


def run_scheduler():
    """Run the scheduler for weekly automated tasks."""
    orchestrator = EventFinderOrchestrator()

    # Run collection and digest weekly on Sunday at 7 AM (collect before digest)
    def weekly_job():
        logger.info("Running weekly event collection...")
        orchestrator.run_pipeline()
        logger.info("Sending weekly digest...")
        orchestrator.send_weekly_digest()

    schedule.every().sunday.at("07:00").do(weekly_job)

    logger.info("Scheduler started. Running tasks...")
    logger.info("  - Weekly collection + digest on Sunday at 7:00 AM")

    # Run initial collection on startup
    orchestrator.run_pipeline()

    while True:
        schedule.run_pending()
        time.sleep(60)


def deploy():
    """Deploy to configured server."""
    if not Config.DEPLOY_HOST:
        print("Error: DEPLOY_HOST not configured in .env")
        print("Add your server IP: DEPLOY_HOST=xxx.xxx.xxx.xxx")
        sys.exit(1)

    host = Config.DEPLOY_HOST
    user = Config.DEPLOY_USER
    ssh_key = os.path.expanduser(Config.DEPLOY_SSH_KEY)

    print(f"Deploying to {user}@{host}...")

    # Build SSH command
    if ssh_key and os.path.exists(ssh_key):
        ssh_opts = f"-i {ssh_key}"
    else:
        ssh_opts = ""
        print("Note: No SSH key found, will prompt for password")

    project_dir = Path(__file__).parent

    # Create tarball excluding unnecessary files
    print("Creating deployment package...")
    tar_cmd = (
        f"tar -czf /tmp/eventfinder.tar.gz "
        f"--exclude='__pycache__' "
        f"--exclude='*.pyc' "
        f"--exclude='.git' "
        f"--exclude='venv' "
        f"--exclude='data/*.db' "
        f"--exclude='.env' "
        f"--exclude='*.log' "
        f"-C {project_dir.parent} {project_dir.name}"
    )
    subprocess.run(tar_cmd, shell=True, check=True)

    # Upload
    print("Uploading to server...")
    scp_cmd = f"scp {ssh_opts} /tmp/eventfinder.tar.gz {user}@{host}:/tmp/"
    subprocess.run(scp_cmd, shell=True, check=True)

    # Deploy on server
    print("Installing on server...")
    deploy_script = """
    set -e
    cd /tmp
    tar -xzf eventfinder.tar.gz
    sudo mkdir -p /opt/eventfinder
    sudo cp -r eventfinder/* /opt/eventfinder/
    cd /opt/eventfinder

    # Create venv if doesn't exist
    if [ ! -d "venv" ]; then
        python3 -m venv venv
    fi

    source venv/bin/activate
    pip install -q -r requirements.txt

    # Create .env if doesn't exist
    if [ ! -f ".env" ]; then
        cp .env.example .env
        echo "Created .env - please edit with your API keys"
    fi

    # Initialize database
    python main.py init

    echo "Deployment complete!"
    echo "Next: Edit /opt/eventfinder/.env and run: python main.py test"
    """

    ssh_cmd = f"ssh {ssh_opts} {user}@{host} 'bash -s'"
    subprocess.run(ssh_cmd, input=deploy_script.encode(), shell=True, check=True)

    print("\nDeployment complete!")
    print(f"SSH into your server and configure: ssh {user}@{host}")
    print("Then edit /opt/eventfinder/.env with your API keys")


def main():
    """Main entry point."""
    parser = argparse.ArgumentParser(
        description="Bay Area Family Events Notifier"
    )
    parser.add_argument(
        "command",
        choices=["run", "collect", "digest", "test", "scheduler", "init", "deploy"],
        help="Command to run"
    )
    parser.add_argument(
        "--no-alerts",
        action="store_true",
        help="Skip sending urgent alerts"
    )

    args = parser.parse_args()

    # Deploy doesn't need validation
    if args.command == "deploy":
        deploy()
        return

    # Validate configuration
    missing = Config.validate()
    if missing and args.command not in ["init"]:
        logger.error(f"Missing required configuration: {', '.join(missing)}")
        logger.error("Please set these in your .env file")
        sys.exit(1)

    if args.command == "init":
        logger.info("Initializing database...")
        init_db()
        logger.info("Creating .env file from template if needed...")
        from pathlib import Path
        import shutil
        env_example = Path(__file__).parent / ".env.example"
        env_file = Path(__file__).parent / ".env"
        if env_example.exists() and not env_file.exists():
            shutil.copy(env_example, env_file)
            logger.info("Created .env file - please edit with your API keys")
        logger.info("Initialization complete!")

    elif args.command == "run":
        init_db()
        orchestrator = EventFinderOrchestrator()
        result = orchestrator.run_pipeline(send_alerts=not args.no_alerts)
        logger.info(f"Pipeline complete: {result}")

    elif args.command == "collect":
        init_db()
        orchestrator = EventFinderOrchestrator()
        result = orchestrator.run_pipeline(send_alerts=False)
        logger.info(f"Collection complete: {result}")

    elif args.command == "digest":
        init_db()
        orchestrator = EventFinderOrchestrator()
        orchestrator.send_weekly_digest()

    elif args.command == "test":
        logger.info("Testing configuration...")

        # Show profile info
        child_age = USER_PROFILE["family"]["child_age_years"]
        logger.info(f"Child age: {child_age:.1f} years")
        logger.info(f"Availability: {USER_PROFILE['availability']}")
        logger.info(f"Radius: {USER_PROFILE['radius_miles']} miles")
        logger.info(f"LLM Provider: {Config.LLM_PROVIDER}")

        logger.info("Testing Telegram notification...")
        notifier = TelegramNotifier()
        if notifier.send_test_message():
            logger.info("Test message sent successfully!")
        else:
            logger.error("Failed to send test message")
            sys.exit(1)

    elif args.command == "scheduler":
        init_db()
        run_scheduler()


if __name__ == "__main__":
    main()
