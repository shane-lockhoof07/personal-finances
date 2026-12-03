"""The monthly email report, run by the `reports` CronJob.

    python report_job.py          # sends only on the first Friday of the month
    python report_job.py --force  # sends now, for the previous month

It renders charts with headless Chromium (Playwright), which is why it has its
own image and is not part of the API.
"""

import asyncio
import calendar
import sys
from datetime import datetime, timedelta

from chart_renderer import chart_renderer
from email_service import email_service
from routers.reports import get_monthly_report
from scripts.db import get_db_connection_direct


def get_previous_month():
    """Get the previous month and year."""
    today = datetime.now()
    first_day_this_month = today.replace(day=1)
    last_day_prev_month = first_day_this_month - timedelta(days=1)

    month_name = calendar.month_name[last_day_prev_month.month]
    year = str(last_day_prev_month.year)

    return month_name, year


def is_first_friday():
    """Check if today is the first Friday of the month."""
    today = datetime.now()

    # Check if today is Friday (4 = Friday)
    if today.weekday() != 4:
        return False

    # Check if this is the first Friday (day 1-7)
    return 1 <= today.day <= 7


async def send_scheduled_report(force: bool = False):
    """
    Send the monthly report for the previous month.
    This function is called by the scheduler on the first Friday of each month.
    """
    try:
        # Verify it's the first Friday
        if not force and not is_first_friday():
            print(f"Skipping scheduled report - not first Friday (today: {datetime.now().strftime('%Y-%m-%d %A')})")
            return

        print("Starting scheduled monthly report...")

        # Get previous month
        month, year = get_previous_month()
        print(f"Generating report for {month} {year}")

        # Get database connection (using direct connection for non-FastAPI context)
        conn = get_db_connection_direct()

        try:
            # Fetch report data (get_monthly_report is not async, don't await)
            report_data = get_monthly_report(month, year, conn)

            # Generate chart images using Playwright with custom HTML templates
            print("Rendering charts...")
            chart_images = {}

            try:
                # Render Sankey chart
                if report_data.get('sankey_data'):
                    print("Rendering Sankey chart...")
                    sankey_img = await chart_renderer.render_sankey_chart(report_data['sankey_data'])
                    if sankey_img:
                        chart_images['sankey'] = sankey_img
                        print("✓ Sankey chart rendered")

                # Render current month pie chart
                if report_data.get('category_spending'):
                    print("Rendering current month pie chart...")
                    pie_current_img = await chart_renderer.render_pie_chart(
                        report_data['category_spending'],
                        f"{month} {year}"
                    )
                    if pie_current_img:
                        chart_images['pie_current'] = pie_current_img
                        print("✓ Current month pie chart rendered")

                # Render 12-month average pie chart
                if report_data.get('category_spending_12mo_avg'):
                    print("Rendering 12-month average pie chart...")
                    pie_12mo_img = await chart_renderer.render_pie_chart(
                        report_data['category_spending_12mo_avg'],
                        "12-Month Average"
                    )
                    if pie_12mo_img:
                        chart_images['pie_12mo'] = pie_12mo_img
                        print("✓ 12-month average pie chart rendered")

                # Render net worth bar chart
                if report_data.get('net_worth_history'):
                    print("Rendering net worth bar chart...")
                    bar_img = await chart_renderer.render_bar_chart(
                        report_data['net_worth_history'],
                        "Net Worth Trend (12 Months)"
                    )
                    if bar_img:
                        chart_images['net_worth_bar'] = bar_img
                        print("✓ Net worth bar chart rendered")

                # Cleanup browser resources
                await chart_renderer.cleanup()

            except Exception as chart_error:
                print(f"Error rendering charts: {str(chart_error)}")
                import traceback
                traceback.print_exc()
                # Continue without charts if rendering fails
                chart_images = None

            # Send email with chart images
            print("Sending email...")
            success = email_service.send_monthly_report(
                month=month,
                year=year,
                report_data=report_data,
                chart_images=chart_images if chart_images else None
            )

            if success and not email_service.is_configured:
                print(f"Report for {month} {year} built; email is not configured, so nothing was sent")
            elif success:
                print(f"Successfully sent scheduled report for {month} {year}")
            else:
                print(f"Failed to send scheduled report for {month} {year}")
        finally:
            conn.close()

    except Exception as e:
        print(f"Error in scheduled report: {str(e)}")


if __name__ == "__main__":
    asyncio.run(send_scheduled_report(force="--force" in sys.argv))
