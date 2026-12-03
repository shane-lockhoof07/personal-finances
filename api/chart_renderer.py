"""
Chart rendering service using Playwright for server-side chart generation.
"""
import asyncio
import base64
import json
import os
from typing import Dict, Optional
from playwright.async_api import async_playwright

# The pages ask for ECharts from a CDN; every such request is answered from
# the copy in the image (vendored at build time, checksum-pinned) and any
# other request is refused, so rendering needs no network access.
ECHARTS_URL = "https://cdn.jsdelivr.net/npm/echarts@5.6.0/dist/echarts.min.js"
ECHARTS_PATH = os.getenv("ECHARTS_PATH", os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor", "echarts.min.js"))


class ChartRenderer:
    """Service for rendering ECharts using Playwright."""

    def __init__(self):
        self._browser = None
        self._context = None
        # Get the UI URL from environment or default to localhost
        self.ui_url = os.getenv('UI_URL', 'http://web:8080/finances')

    async def _ensure_browser(self):
        """Ensure browser is initialized."""
        if not self._browser:
            playwright = await async_playwright().start()
            self._browser = await playwright.chromium.launch(
                args=['--no-sandbox', '--disable-dev-shm-usage']
            )
            self._context = await self._browser.new_context(
                viewport={'width': 1200, 'height': 800}
            )

            async def _route(route):
                if route.request.url == ECHARTS_URL:
                    await route.fulfill(path=ECHARTS_PATH, content_type="application/javascript")
                else:
                    await route.abort()

            await self._context.route("**/*", _route)

    async def _close_browser(self):
        """Close browser if open."""
        if self._browser:
            await self._browser.close()
            self._browser = None
            self._context = None

    async def render_charts_from_vue_app(self, month: str, year: str) -> Optional[Dict[str, str]]:
        """
        Render charts by loading the actual Vue Reports page and extracting images.
        This ensures 100% identical charts to the manual process.

        Args:
            month: Month name (e.g., "February")
            year: Year as string (e.g., "2026")

        Returns:
            Dictionary with chart images as base64 strings:
            {
                'sankey': 'base64...',
                'pie_current': 'base64...',
                'pie_12mo': 'base64...',
                'net_worth_bar': 'base64...'
            }
        """
        try:
            await self._ensure_browser()
            page = await self._context.new_page()

            print(f"Loading Vue Reports page at {self.ui_url}/reports...")

            # Navigate to the Reports page
            await page.goto(f"{self.ui_url}/reports", wait_until='domcontentloaded', timeout=30000)

            # Wait for Vue app to mount - look for the app container
            print("Waiting for Vue app to load...")
            await page.wait_for_selector('#app', timeout=10000)

            # Wait a bit more for Vue to fully initialize
            await page.wait_for_timeout(2000)

            # Check if page loaded successfully
            title = await page.title()
            print(f"Page loaded: {title}")

            print(f"Setting month to '{month}' and year to '{year}'...")

            # Find all input fields and try to identify month/year by position
            inputs = await page.query_selector_all('input')
            print(f"Found {len(inputs)} input fields")

            # Usually the first two visible inputs are month and year
            visible_inputs = []
            for inp in inputs:
                is_visible = await inp.is_visible()
                if is_visible:
                    visible_inputs.append(inp)

            if len(visible_inputs) >= 2:
                print("Interacting with month dropdown...")
                # Click first input (month)
                await visible_inputs[0].click()
                await page.wait_for_timeout(500)

                # Type the month
                await visible_inputs[0].fill('')  # Clear first
                await visible_inputs[0].type(month, delay=50)
                await page.wait_for_timeout(500)

                # Press Enter or click the dropdown item
                await page.keyboard.press('Enter')
                await page.wait_for_timeout(1000)

                print("Interacting with year dropdown...")
                # Click second input (year)
                await visible_inputs[1].click()
                await page.wait_for_timeout(500)

                # Type the year
                await visible_inputs[1].fill('')  # Clear first
                await visible_inputs[1].type(str(year), delay=50)
                await page.wait_for_timeout(500)

                # Press Enter
                await page.keyboard.press('Enter')
                await page.wait_for_timeout(2000)
            else:
                print(f"Warning: Expected 2+ visible inputs, found {len(visible_inputs)}")

            # Wait for charts to render - charts should appear after selections
            print("Waiting for charts to render...")
            await page.wait_for_timeout(10000)

            print("Extracting chart images...")

            # Try to extract chart images by finding all ECharts instances
            chart_images = await page.evaluate("""
                () => {
                    const images = {};

                    // Get all divs and check each for an ECharts instance
                    const allDivs = document.querySelectorAll('div');
                    let chartIndex = 0;

                    allDivs.forEach(div => {
                        try {
                            const chart = echarts.getInstanceByDom(div);
                            if (chart) {
                                const dataUrl = chart.getDataURL({
                                    type: 'png',
                                    pixelRatio: 2,
                                    backgroundColor: '#1e1e1e'
                                });

                                // Try to identify chart type
                                const option = chart.getOption();
                                const seriesType = option && option.series && option.series[0] ? option.series[0].type : null;

                                if (seriesType === 'sankey') {
                                    images.sankey = dataUrl;
                                } else if (seriesType === 'pie') {
                                    // Distinguish between current and 12-month average
                                    if (!images.pie_current) {
                                        images.pie_current = dataUrl;
                                    } else {
                                        images.pie_12mo = dataUrl;
                                    }
                                } else if (seriesType === 'bar') {
                                    images.net_worth_bar = dataUrl;
                                } else {
                                    // Fallback naming
                                    images['chart_' + chartIndex] = dataUrl;
                                    chartIndex++;
                                }
                            }
                        } catch (e) {
                            // Silently skip divs that aren't charts
                        }
                    });

                    return images;
                }
            """)

            # If we got no images, take a screenshot for debugging
            if not chart_images or len(chart_images) == 0:
                print("No charts found via JavaScript, taking debug screenshot...")
                screenshot = await page.screenshot()
                # Save for debugging (optional)
                print(f"Screenshot taken (not saving to conserve space)")

            await page.close()

            if chart_images and len(chart_images) > 0:
                print(f"✓ Successfully extracted {len(chart_images)} chart images")
                return chart_images
            else:
                print("⚠ No charts extracted")
                return None

        except Exception as e:
            print(f"Error rendering charts from Vue app: {str(e)}")
            import traceback
            traceback.print_exc()
            return None

    async def render_sankey_chart(self, sankey_data: Dict) -> Optional[str]:
        """
        Render Sankey chart and return base64 encoded PNG.

        Args:
            sankey_data: Dictionary with 'nodes' and 'links' for Sankey diagram

        Returns:
            Base64 encoded PNG image string
        """
        try:
            await self._ensure_browser()
            page = await self._context.new_page()

            # Create HTML with ECharts
            html_content = self._generate_sankey_html(sankey_data)
            await page.set_content(html_content)

            # Wait for chart to render
            await page.wait_for_timeout(2000)

            # Take screenshot
            chart_element = await page.query_selector('#chart')
            screenshot = await chart_element.screenshot()

            await page.close()

            # Encode as base64
            return base64.b64encode(screenshot).decode('utf-8')

        except Exception as e:
            print(f"Error rendering Sankey chart: {str(e)}")
            return None

    async def render_pie_chart(self, category_data: list, title: str) -> Optional[str]:
        """
        Render pie chart and return base64 encoded PNG.

        Args:
            category_data: List of category spending data
            title: Chart title

        Returns:
            Base64 encoded PNG image string
        """
        try:
            await self._ensure_browser()
            page = await self._context.new_page()

            # Create HTML with ECharts
            html_content = self._generate_pie_html(category_data, title)
            await page.set_content(html_content)

            # Wait longer for chart to fully render labels
            await page.wait_for_timeout(3000)

            # Take screenshot
            chart_element = await page.query_selector('#chart')
            screenshot = await chart_element.screenshot()

            await page.close()

            # Encode as base64
            return base64.b64encode(screenshot).decode('utf-8')

        except Exception as e:
            print(f"Error rendering pie chart: {str(e)}")
            return None

    async def render_bar_chart(self, net_worth_data: list, title: str) -> Optional[str]:
        """
        Render stacked bar chart and return base64 encoded PNG.

        Args:
            net_worth_data: List of net worth data by month
            title: Chart title

        Returns:
            Base64 encoded PNG image string
        """
        try:
            await self._ensure_browser()
            page = await self._context.new_page()

            # Create HTML with ECharts
            html_content = self._generate_bar_html(net_worth_data, title)
            await page.set_content(html_content)

            # Wait for chart to render
            await page.wait_for_timeout(2000)

            # Take screenshot
            chart_element = await page.query_selector('#chart')
            screenshot = await chart_element.screenshot()

            await page.close()

            # Encode as base64
            return base64.b64encode(screenshot).decode('utf-8')

        except Exception as e:
            print(f"Error rendering bar chart: {str(e)}")
            return None

    def _generate_sankey_html(self, sankey_data: Dict) -> str:
        """Generate HTML for Sankey chart matching Vue component styling."""
        nodes_json = json.dumps(sankey_data.get('nodes', []))
        links_json = json.dumps(sankey_data.get('links', []))

        return f"""
        <!DOCTYPE html>
        <html>
        <head>
            <meta charset="utf-8">
            <script src="https://cdn.jsdelivr.net/npm/echarts@5.6.0/dist/echarts.min.js"></script>
        </head>
        <body style="margin: 0; padding: 0; background-color: #1e1e1e;">
            <div id="chart" style="width: 1400px; height: 900px;"></div>
            <script>
                var chart = echarts.init(document.getElementById('chart'));

                var nodes = {nodes_json};
                var links = {links_json};

                var option = {{
                    backgroundColor: '#1e1e1e',
                    title: {{
                        text: 'Cash Flow (Sankey Diagram)',
                        left: 'center',
                        top: 15,
                        textStyle: {{
                            color: '#FFFFFF',
                            fontSize: 20,
                            fontWeight: 'bold'
                        }}
                    }},
                    tooltip: {{
                        trigger: 'item',
                        triggerOn: 'mousemove',
                        formatter: function(params) {{
                            if (params.dataType === 'edge') {{
                                return params.data.source + ' → ' + params.data.target + '<br/>$' + params.value.toLocaleString();
                            }} else {{
                                return params.name + '<br/>Total: $' + params.value.toLocaleString();
                            }}
                        }},
                        backgroundColor: 'rgba(50,50,50,0.9)',
                        borderColor: '#333',
                        textStyle: {{ color: '#fff' }}
                    }},
                    series: [{{
                        type: 'sankey',
                        data: nodes,
                        links: links,
                        emphasis: {{ focus: 'adjacency' }},
                        lineStyle: {{
                            color: 'gradient',
                            curveness: 0.6,
                            opacity: 0.25
                        }},
                        label: {{
                            color: '#FFFFFF',
                            fontSize: 14,
                            fontWeight: 'bold',
                            formatter: function(params) {{
                                // Format with better spacing
                                return params.name + '\\n$' + params.value.toLocaleString();
                            }},
                            lineHeight: 18
                        }},
                        itemStyle: {{
                            borderWidth: 2,
                            borderColor: '#1e1e1e'
                        }},
                        layoutIterations: 32,
                        nodeGap: 60,
                        nodeWidth: 20,
                        left: '5%',
                        right: '15%',
                        top: '12%',
                        bottom: '8%',
                        nodeAlign: 'justify',
                        orient: 'horizontal'
                    }}]
                }};

                chart.setOption(option);
            </script>
        </body>
        </html>
        """

    def _generate_pie_html(self, category_data: list, title: str) -> str:
        """Generate HTML for pie chart matching Vue component styling."""
        # Color mapping matching SpendingPieChart.vue
        category_color_map = {
            'groceries': '#FF6B6B',
            'gas': '#4ECDC4',
            'automotive': '#45B7D1',
            'housing': '#FFA07A',
            'pet': '#98D8C8',
            'sports': '#F7DC6F',
            'shopping': '#BB8FCE',
            'travel': '#85C1E2',
            'amazon': '#F8B739',
            'personal': '#52B788',
            'gifts': '#E76F51',
            'entertainment': '#2A9D8F',
            'restaurants': '#E9C46A',
            'medical': '#F4A261',
            'education': '#264653',
            'dining out': '#E9C46A',
            'date night': '#FFB84D',
            'other': '#7D8597',
            'work': '#45B7D1',
        }

        default_colors = [
            '#FF6B6B', '#4ECDC4', '#45B7D1', '#FFA07A', '#98D8C8',
            '#F7DC6F', '#BB8FCE', '#85C1E2', '#F8B739', '#52B788',
            '#E76F51', '#2A9D8F', '#E9C46A', '#F4A261', '#264653'
        ]

        # Sort by spent descending and filter out very small amounts (less than $10)
        sorted_data = sorted(category_data, key=lambda x: x['spent'], reverse=True)
        sorted_data = [cat for cat in sorted_data if cat['spent'] >= 10]

        # Prepare data with colors
        pie_data = []
        for idx, cat in enumerate(sorted_data):
            if cat['spent'] > 0:
                category_key = cat['category'].lower()
                color = category_color_map.get(category_key, default_colors[idx % len(default_colors)])

                pie_data.append({
                    'name': cat['category'].title(),
                    'value': cat['spent'],
                    'budget': cat.get('budget', 0),
                    'itemStyle': {'color': color, 'borderColor': '#1e1e1e', 'borderWidth': 2}
                })

        data_json = json.dumps(pie_data)

        return f"""
        <!DOCTYPE html>
        <html>
        <head>
            <meta charset="utf-8">
            <script src="https://cdn.jsdelivr.net/npm/echarts@5.6.0/dist/echarts.min.js"></script>
        </head>
        <body style="margin: 0; padding: 0; background-color: #1e1e1e;">
            <div id="chart" style="width: 800px; height: 650px;"></div>
            <script>
                var chart = echarts.init(document.getElementById('chart'));

                var option = {{
                    backgroundColor: '#1e1e1e',
                    tooltip: {{
                        trigger: 'item',
                        formatter: function(params) {{
                            return '<div style="font-weight: bold; margin-bottom: 5px;">' + params.name + '</div>' +
                                   '<div>Spent: $' + params.value.toLocaleString() + '</div>' +
                                   '<div>Budget: $' + params.data.budget.toLocaleString() + '</div>' +
                                   '<div>Percentage: ' + params.percent + '%</div>';
                        }},
                        backgroundColor: 'rgba(50,50,50,0.9)',
                        borderColor: '#333',
                        textStyle: {{ color: '#fff' }}
                    }},
                    series: [{{
                        type: 'pie',
                        radius: ['28%', '52%'],
                        center: ['50%', '50%'],
                        data: {data_json},
                        avoidLabelOverlap: true,
                        emphasis: {{
                            itemStyle: {{
                                shadowBlur: 10,
                                shadowOffsetX: 0,
                                shadowColor: 'rgba(0, 0, 0, 0.5)'
                            }}
                        }},
                        label: {{
                            show: true,
                            position: 'outside',
                            distanceToLabelLine: 15,
                            formatter: function(params) {{
                                var spent = params.value.toLocaleString();
                                var budget = params.data.budget.toLocaleString();
                                return '{{name|' + params.name + '}}\\n{{spent|Spent: $' + spent + '}}\\n{{budget|Budget: $' + budget + '}}';
                            }},
                            rich: {{
                                name: {{ fontSize: 13, fontWeight: 'bold', color: '#FFFFFF', lineHeight: 18 }},
                                spent: {{ fontSize: 11, color: '#CCCCCC', lineHeight: 16 }},
                                budget: {{ fontSize: 11, color: '#AAAAAA', lineHeight: 16 }}
                            }},
                            color: '#FFFFFF'
                        }},
                        labelLine: {{
                            show: true,
                            length: 25,
                            length2: 50,
                            smooth: 0.2,
                            lineStyle: {{ color: '#FFFFFF', width: 1.5 }}
                        }},
                        itemStyle: {{
                            borderColor: '#1e1e1e',
                            borderWidth: 2
                        }}
                    }}],
                    graphic: [{{
                        type: 'text',
                        left: 'center',
                        top: 'center',
                        style: {{
                            text: '{title}',
                            textAlign: 'center',
                            fill: '#FFFFFF',
                            fontSize: 16,
                            fontWeight: 'bold'
                        }}
                    }}]
                }};

                chart.setOption(option);
            </script>
        </body>
        </html>
        """

    def _generate_bar_html(self, net_worth_data: list, title: str) -> str:
        """Generate HTML for stacked bar chart matching Vue component styling."""
        months = [f"{d['month']} {d['year']}" for d in net_worth_data]
        investments = [d['investments'] for d in net_worth_data]
        savings = [d['savings'] for d in net_worth_data]
        totals = [d['savings'] + d['investments'] for d in net_worth_data]

        months_json = json.dumps(months)
        investments_json = json.dumps(investments)

        # Prepare savings data with totals for tooltip
        savings_data = [{'value': s, 'total': t} for s, t in zip(savings, totals)]
        savings_json = json.dumps(savings_data)

        return f"""
        <!DOCTYPE html>
        <html>
        <head>
            <meta charset="utf-8">
            <script src="https://cdn.jsdelivr.net/npm/echarts@5.6.0/dist/echarts.min.js"></script>
        </head>
        <body style="margin: 0; padding: 0; background-color: #1e1e1e;">
            <div id="chart" style="width: 1400px; height: 500px;"></div>
            <script>
                var chart = echarts.init(document.getElementById('chart'));

                var option = {{
                    backgroundColor: '#1e1e1e',
                    title: {{
                        text: '{title}',
                        left: 'center',
                        top: 15,
                        textStyle: {{
                            color: '#FFFFFF',
                            fontSize: 20,
                            fontWeight: 'bold'
                        }}
                    }},
                    tooltip: {{
                        trigger: 'axis',
                        axisPointer: {{ type: 'shadow' }},
                        formatter: function(params) {{
                            var tooltip = '<div style="font-weight: bold; margin-bottom: 5px;">' + params[0].name + '</div>';
                            var totalValue = 0;
                            params.forEach(function(param) {{
                                var value = typeof param.value === 'object' ? param.value.value : param.value;
                                var colorSpan = '<span style="display:inline-block;margin-right:5px;border-radius:50%;width:10px;height:10px;background-color:' + param.color + ';"></span>';
                                tooltip += '<div style="padding: 3px 0">' + colorSpan + param.seriesName + ': $' + value.toLocaleString() + '</div>';
                                totalValue += value;
                            }});
                            tooltip += '<div style="font-weight: bold; margin-top: 5px; padding-top: 5px; border-top: 1px solid #666;">Total: $' + totalValue.toLocaleString() + '</div>';
                            return tooltip;
                        }},
                        backgroundColor: 'rgba(50,50,50,0.9)',
                        borderColor: '#333',
                        textStyle: {{ color: '#fff' }}
                    }},
                    legend: {{
                        data: ['Investments', 'Savings'],
                        bottom: 0,
                        textStyle: {{
                            color: '#FFFFFF',
                            fontSize: 13,
                            fontWeight: '500'
                        }}
                    }},
                    grid: {{
                        left: '3%',
                        right: '4%',
                        bottom: '10%',
                        top: '15%',
                        containLabel: true
                    }},
                    xAxis: {{
                        type: 'category',
                        data: {months_json},
                        axisLabel: {{
                            color: '#FFFFFF',
                            rotate: 45,
                            fontSize: 13,
                            fontWeight: '500'
                        }},
                        axisLine: {{
                            lineStyle: {{ color: '#FFFFFF', width: 2 }}
                        }}
                    }},
                    yAxis: {{
                        type: 'value',
                        name: 'Net Worth',
                        nameLocation: 'middle',
                        nameGap: 60,
                        nameTextStyle: {{
                            color: '#FFFFFF',
                            fontSize: 16,
                            fontWeight: 'bold'
                        }},
                        axisLabel: {{
                            color: '#FFFFFF',
                            fontSize: 13,
                            fontWeight: '500',
                            formatter: function(value) {{
                                return '$' + (value / 1000).toFixed(0) + 'k';
                            }}
                        }},
                        axisLine: {{
                            lineStyle: {{ color: '#FFFFFF', width: 2 }}
                        }},
                        splitLine: {{
                            lineStyle: {{ color: '#444', width: 1 }}
                        }}
                    }},
                    series: [
                        {{
                            name: 'Investments',
                            type: 'bar',
                            stack: 'total',
                            data: {investments_json},
                            itemStyle: {{ color: '#74b9ff' }},
                            emphasis: {{ focus: 'series' }},
                            label: {{
                                show: true,
                                position: 'inside',
                                formatter: function(params) {{
                                    if (params.value > 3000) {{
                                        return '$' + (params.value / 1000).toFixed(0) + 'k';
                                    }}
                                    return '';
                                }},
                                color: '#1e1e1e',
                                fontSize: 14,
                                fontWeight: 'bold'
                            }}
                        }},
                        {{
                            name: 'Savings',
                            type: 'bar',
                            stack: 'total',
                            data: {savings_json},
                            itemStyle: {{ color: '#55efc4' }},
                            emphasis: {{ focus: 'series' }},
                            label: {{
                                show: true,
                                position: 'inside',
                                formatter: function(params) {{
                                    if (params.data.value > 2000) {{
                                        return '$' + (params.data.value / 1000).toFixed(0) + 'k';
                                    }}
                                    return '';
                                }},
                                color: '#1e1e1e',
                                fontSize: 14,
                                fontWeight: 'bold'
                            }}
                        }}
                    ]
                }};

                chart.setOption(option);
            </script>
        </body>
        </html>
        """

    async def cleanup(self):
        """Clean up resources."""
        await self._close_browser()


# Global instance
chart_renderer = ChartRenderer()
