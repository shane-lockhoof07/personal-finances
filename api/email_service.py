"""
Email service for sending monthly financial reports.
"""
import os
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.mime.image import MIMEImage
from typing import Dict, List



def _int_env(name: str, default: int) -> int:
    """Parse an int env var, treating empty/blank as unset.

    os.getenv's default only applies when the var is missing; a present-but-empty
    value (e.g. SMTP_PORT="" from a secret with no value) would otherwise reach
    int("") and raise. Email config is optional, so never let it raise.
    """
    val = os.getenv(name, "")
    return int(val) if val.strip() else default


class EmailService:
    """Service for sending email reports.

    Email is an optional feature. The service is always constructable (it never
    raises on missing/empty config) and reports whether it is actually usable via
    ``is_configured``. Callers rely on ``send_monthly_report`` to no-op cleanly
    when unconfigured, so an unset/empty mailer can never break the app.
    """

    def __init__(self):
        self.smtp_host = os.getenv("SMTP_HOST", "")
        self.smtp_port = _int_env("SMTP_PORT", 587)
        self.smtp_user = os.getenv("SMTP_USER", "")
        self.smtp_password = os.getenv("SMTP_PASSWORD", "")
        self.sender_email = os.getenv("SENDER_EMAIL", "") or self.smtp_user

        # Support multiple recipients (comma-separated)
        recipient_emails = os.getenv("RECIPIENT_EMAILS", "")
        if recipient_emails.strip():
            self.recipient_emails = [e.strip() for e in recipient_emails.split(",") if e.strip()]
        else:
            self.recipient_emails = []

    @property
    def is_configured(self) -> bool:
        """True only when enough is set to actually send mail."""
        return bool(
            self.smtp_host
            and self.smtp_user
            and self.smtp_password
            and self.sender_email
            and self.recipient_emails
        )

    def send_monthly_report(
        self,
        month: str,
        year: str,
        report_data: Dict,
        chart_images: Dict[str, bytes] = None
    ):
        """
        Send monthly financial report via email.

        Args:
            month: Month name (e.g., "January")
            year: Year as string (e.g., "2025")
            report_data: Dictionary containing report data
            chart_images: Dictionary mapping chart names to base64 image data

        Returns:
            True if email sent successfully, error message string otherwise
        """
        try:
            if not self.is_configured:
                error_msg = (
                    "Email is not configured (need SMTP_HOST, SMTP_USER, "
                    "SMTP_PASSWORD, SENDER_EMAIL, and RECIPIENT_EMAILS). "
                    "Skipping email report."
                )
                print(error_msg)
                return error_msg

            # Create message
            msg = MIMEMultipart('related')
            msg['Subject'] = f'Monthly Financial Report - {month} {year}'
            msg['From'] = self.sender_email
            msg['To'] = ", ".join(self.recipient_emails)

            # Create HTML body
            html_body = self._generate_html_report(month, year, report_data, chart_images)

            # Attach HTML body
            msg_alternative = MIMEMultipart('alternative')
            msg.attach(msg_alternative)
            msg_alternative.attach(MIMEText(html_body, 'html'))

            # Attach images if provided
            if chart_images:
                for chart_name, image_data in chart_images.items():
                    # Handle different image data formats
                    import base64

                    if isinstance(image_data, str):
                        if image_data.startswith('data:image'):
                            # Format: data:image/png;base64,xxxxx
                            image_data = base64.b64decode(image_data.split(',')[1])
                        else:
                            # Plain base64 string (from chart_renderer)
                            image_data = base64.b64decode(image_data)
                    # else: already bytes, use as-is

                    img = MIMEImage(image_data)
                    img.add_header('Content-ID', f'<{chart_name}>')
                    msg.attach(img)

            # Send email
            with smtplib.SMTP(self.smtp_host, self.smtp_port) as server:
                server.starttls()
                server.login(self.smtp_user, self.smtp_password)
                server.send_message(msg)

            recipients_str = ", ".join(self.recipient_emails)
            print(f"Email sent successfully to {recipients_str}")
            return True

        except Exception as e:
            error_msg = f"Failed to send email: {str(e)}"
            print(error_msg)
            return error_msg

    def _generate_html_report(
        self,
        month: str,
        year: str,
        report_data: Dict,
        chart_images: Dict[str, bytes] = None
    ) -> str:
        """Generate HTML content for the email report."""

        # Extract data
        category_spending = report_data.get('category_spending', [])
        net_worth_history = report_data.get('net_worth_history', [])
        coast_fire = report_data.get('coast_fire', {})

        # Build category spending table
        category_table_rows = ""
        for cat in category_spending:
            category_name = cat['category'].title()
            spent = f"${cat['spent']:,.0f}"
            budget = f"${cat['budget']:,.0f}"
            monthly_to_budget = f"${cat['monthly_to_budget']:,.0f}"
            annual_remaining = f"${cat['annual_remaining']:,.0f}"

            category_table_rows += f"""
            <tr>
                <td style="padding: 8px; border-bottom: 1px solid #ddd;">{category_name}</td>
                <td style="padding: 8px; border-bottom: 1px solid #ddd; text-align: right;">{spent}</td>
                <td style="padding: 8px; border-bottom: 1px solid #ddd; text-align: right;">{budget}</td>
                <td style="padding: 8px; border-bottom: 1px solid #ddd; text-align: right;">{monthly_to_budget}</td>
                <td style="padding: 8px; border-bottom: 1px solid #ddd; text-align: right;">{annual_remaining}</td>
            </tr>
            """

        # Build net worth table
        net_worth_header = ""
        investments_row = ""
        savings_row = ""

        for month_data in net_worth_history[-6:]:  # Last 6 months
            net_worth_header += f'<th style="padding: 8px; text-align: right; border-bottom: 2px solid #ddd;">{month_data["month"]}</th>'
            investments_row += f'<td style="padding: 8px; text-align: right; border-bottom: 1px solid #ddd;">${month_data["investments"]:,.0f}</td>'
            savings_row += f'<td style="padding: 8px; text-align: right; border-bottom: 1px solid #ddd;">${month_data["savings"]:,.0f}</td>'

        # Coast Fire section
        coast_fire_html = ""
        if coast_fire:
            if coast_fire.get('coast_fire_year'):
                coast_fire_html = f"""
                <div style="text-align: center; margin: 20px 0; padding: 15px; background-color: #e8f5e9; border-radius: 8px;">
                    <h3 style="color: #2e7d32; margin: 0;">Coast Fire Projected: {coast_fire['coast_fire_year']}</h3>
                    <p style="margin: 5px 0; color: #555;">Annual Spending: ${coast_fire['annual_spending']:,.0f} in today's dollars</p>
                </div>
                """
            else:
                coast_fire_html = f"""
                <div style="text-align: center; margin: 20px 0; padding: 15px; background-color: #fff3e0; border-radius: 8px;">
                    <h3 style="color: #e65100; margin: 0;">Coast Fire: Not achievable by 2060</h3>
                    <p style="margin: 5px 0; color: #555;">Need ${coast_fire['nest_egg_needed']:,.0f} with current investments</p>
                </div>
                """

        # Build image sections
        chart_sections = ""
        if chart_images:
            if 'sankey' in chart_images:
                chart_sections += f'''
                <div style="margin: 30px 0; text-align: center;">
                    <h3 style="color: #333;">Cash Flow (Sankey Diagram)</h3>
                    <img src="cid:sankey" style="max-width: 100%; height: auto;" />
                </div>
                '''

            if 'pie_current' in chart_images or 'pie_12mo' in chart_images:
                chart_sections += '<div style="margin: 30px 0;">'
                chart_sections += '<h3 style="color: #333; text-align: center;">Spending by Category</h3>'
                chart_sections += '<table style="width: 100%; border-collapse: collapse;"><tr>'

                if 'pie_current' in chart_images:
                    chart_sections += f'''
                    <td style="width: 50%; text-align: center; padding: 10px;">
                        <img src="cid:pie_current" style="max-width: 100%; height: auto;" />
                    </td>
                    '''

                if 'pie_12mo' in chart_images:
                    chart_sections += f'''
                    <td style="width: 50%; text-align: center; padding: 10px;">
                        <img src="cid:pie_12mo" style="max-width: 100%; height: auto;" />
                    </td>
                    '''

                chart_sections += '</tr></table></div>'

            if 'net_worth_bar' in chart_images:
                chart_sections += f'''
                <div style="margin: 30px 0; text-align: center;">
                    <h3 style="color: #333;">Net Worth Trend (12 Months)</h3>
                    <img src="cid:net_worth_bar" style="max-width: 100%; height: auto;" />
                </div>
                '''

        # Generate complete HTML
        html = f"""
        <!DOCTYPE html>
        <html>
        <head>
            <meta charset="UTF-8">
            <meta name="viewport" content="width=device-width, initial-scale=1.0">
        </head>
        <body style="font-family: Arial, sans-serif; line-height: 1.6; color: #333; max-width: 1200px; margin: 0 auto; padding: 20px; background-color: #f5f5f5;">
            <div style="background-color: white; border-radius: 12px; padding: 30px; box-shadow: 0 2px 8px rgba(0,0,0,0.1);">
                <h1 style="color: #1976d2; text-align: center; margin-bottom: 30px;">Monthly Financial Report</h1>
                <h2 style="color: #555; text-align: center; margin-bottom: 30px;">{month} {year}</h2>

                {chart_sections}

                {coast_fire_html}

                <div style="margin-top: 40px;">
                    <h3 style="color: #333; border-bottom: 2px solid #1976d2; padding-bottom: 10px;">Spending by Category</h3>
                    <table style="width: 100%; border-collapse: collapse; margin-top: 20px; background-color: white;">
                        <thead>
                            <tr style="background-color: #f5f5f5;">
                                <th style="padding: 12px; text-align: left; border-bottom: 2px solid #ddd;">Category</th>
                                <th style="padding: 12px; text-align: right; border-bottom: 2px solid #ddd;">Spent</th>
                                <th style="padding: 12px; text-align: right; border-bottom: 2px solid #ddd;">Budget</th>
                                <th style="padding: 12px; text-align: right; border-bottom: 2px solid #ddd;">Monthly to Budget</th>
                                <th style="padding: 12px; text-align: right; border-bottom: 2px solid #ddd;">Annual Remaining</th>
                            </tr>
                        </thead>
                        <tbody>
                            {category_table_rows}
                        </tbody>
                    </table>
                </div>

                <div style="margin-top: 40px;">
                    <h3 style="color: #333; border-bottom: 2px solid #1976d2; padding-bottom: 10px;">Net Worth (Last 6 Months)</h3>
                    <table style="width: 100%; border-collapse: collapse; margin-top: 20px; background-color: white;">
                        <thead>
                            <tr style="background-color: #f5f5f5;">
                                <th style="padding: 12px; text-align: left; border-bottom: 2px solid #ddd;"></th>
                                {net_worth_header}
                            </tr>
                        </thead>
                        <tbody>
                            <tr>
                                <td style="padding: 8px; font-weight: bold; border-bottom: 1px solid #ddd;">Investments</td>
                                {investments_row}
                            </tr>
                            <tr>
                                <td style="padding: 8px; font-weight: bold; border-bottom: 1px solid #ddd;">Savings</td>
                                {savings_row}
                            </tr>
                        </tbody>
                    </table>
                </div>

                <div style="margin-top: 40px; text-align: center; color: #888; font-size: 12px;">
                    <p>This is an automated monthly financial report.</p>
                </div>
            </div>
        </body>
        </html>
        """

        return html


# Global instance
email_service = EmailService()
