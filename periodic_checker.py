#!/usr/bin/env python3
"""
CRU Periodic Agreement Checker

Periodically searches the public Centralny Rejestr Umów (CRU) API for
agreements matching configured filters and sends Telegram notifications
for new matches. Each filter's matches are stored incrementally in its
own CSV file under the data directory.

Usage:
    python periodic_checker.py [--filters filters.yaml] [--config config.ini] [--interval 30] [--once]
"""

import argparse
import logging
import os
import sys
import time
from datetime import datetime, timedelta
from logging.handlers import TimedRotatingFileHandler

from cru_monitor import (
    BusinessHours,
    CRUClient,
    CruChecker,
    TelegramNotifier,
    load_app_config,
    load_filters,
)


def setup_logging(verbose: bool = False, log_dir: str = "logs"):
    level = logging.DEBUG if verbose else logging.INFO
    formatter = logging.Formatter(
        fmt="%(asctime)s [%(levelname)s] %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    root = logging.getLogger()
    root.setLevel(level)

    stream_handler = logging.StreamHandler()
    stream_handler.setFormatter(formatter)
    root.addHandler(stream_handler)

    os.makedirs(log_dir, exist_ok=True)
    # Rotate at midnight, keeping 30 days of logs; older files are pruned.
    file_handler = TimedRotatingFileHandler(
        os.path.join(log_dir, "cru-checker.log"),
        when="midnight",
        backupCount=30,
        encoding="utf-8",
    )
    file_handler.setFormatter(formatter)
    root.addHandler(file_handler)


def run_once(checker: CruChecker, filters, notifier, verbose: bool = False) -> int:
    logger = logging.getLogger(__name__)
    results = checker.check_all(filters)

    total_new = 0
    filters_by_name = {f.name: f for f in filters}
    for name, records in results.items():
        total_new += len(records)
        if not records:
            continue
        label = filters_by_name[name].label
        if verbose:
            for rec in records:
                logger.debug("  - %s: %s", rec.get("nazwa"), rec.get("przedmiotUmowy"))
        if notifier:
            if notifier.notify_new_records(label, records):
                logger.info("Notification sent for filter '%s'", name)
            else:
                logger.error("Failed to send notification for filter '%s'", name)

    return total_new


def main():
    parser = argparse.ArgumentParser(
        description="Periodically check the CRU API for new agreements and send Telegram notifications"
    )
    parser.add_argument("--filters", "-f", default="filters.yaml", help="Filters YAML file (default: filters.yaml)")
    parser.add_argument("--config", "-c", default="config.ini", help="Configuration file (default: config.ini)")
    parser.add_argument("--interval", "-i", type=int, default=None, help="Check interval in minutes (overrides config)")
    parser.add_argument("--once", action="store_true", help="Run once and exit")
    parser.add_argument("--verbose", "-v", action="store_true", help="Enable verbose logging")
    parser.add_argument("--log-dir", default="logs", help="Directory for rotating log files (default: logs)")

    args = parser.parse_args()
    setup_logging(args.verbose, args.log_dir)
    logger = logging.getLogger(__name__)

    try:
        app_config = load_app_config(args.config)
        filters = load_filters(args.filters)
        interval = args.interval or app_config.interval_minutes

        logger.info("Loaded %d filter(s) from %s", len(filters), args.filters)

        notifier = None
        if app_config.telegram_bot_token and app_config.telegram_chat_id:
            notifier = TelegramNotifier(app_config.telegram_bot_token, app_config.telegram_chat_id)
            logger.info("Telegram notifications enabled")
        else:
            logger.warning("Telegram not configured; running without notifications")

        client = CRUClient(min_request_interval=app_config.request_delay_seconds)
        checker = CruChecker(
            client=client,
            data_dir=app_config.data_dir,
            state_path=f"{app_config.data_dir}/state.json",
            overlap_days=app_config.overlap_days,
            page_size=app_config.page_size,
        )

        if args.once:
            logger.info("Running single check...")
            count = run_once(checker, filters, notifier, args.verbose)
            logger.info("Check complete. Found %d new agreement(s) total", count)
        else:
            business = BusinessHours(app_config.schedule)
            sched = app_config.schedule
            if sched.enabled:
                logger.info(
                    "Business-hours mode: checking every %d min, %02d:00-%02d:00 %s%s%s.",
                    interval,
                    sched.start_hour,
                    sched.end_hour,
                    sched.timezone,
                    ", skipping weekends" if sched.skip_weekends else "",
                    ", skipping Polish holidays" if sched.skip_holidays else "",
                )
            else:
                logger.info("Starting periodic checks every %d minutes. Press Ctrl+C to stop.", interval)

            iteration = 0
            while True:
                wait = business.seconds_until_open()
                if wait > 0:
                    resume = datetime.now() + timedelta(seconds=wait)
                    logger.info(
                        "Outside business hours; sleeping %.1f h until %s",
                        wait / 3600,
                        resume.strftime("%Y-%m-%d %H:%M:%S"),
                    )
                    time.sleep(wait)
                    continue

                iteration += 1
                logger.info("--- Check #%d at %s ---", iteration, datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
                count = run_once(checker, filters, notifier, args.verbose)
                logger.info("Check complete. Found %d new agreement(s). Next check in %d minutes...", count, interval)
                time.sleep(interval * 60)

    except KeyboardInterrupt:
        logger.info("Stopped by user")
        sys.exit(0)
    except FileNotFoundError as exc:
        logger.error("File not found: %s", exc)
        sys.exit(1)
    except Exception as exc:  # noqa: BLE001
        logger.error("Fatal error: %s", exc, exc_info=args.verbose)
        sys.exit(1)


if __name__ == "__main__":
    main()
