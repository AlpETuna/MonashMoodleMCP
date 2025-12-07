import os
import time
from playwright.sync_api import sync_playwright
from dotenv import load_dotenv
from bs4 import BeautifulSoup

class MoodleScraper:
    def __init__(self):
        load_dotenv()
        self.email = os.getenv("MOODLE_EMAIL")
        self.password = os.getenv("MOODLE_PASSWORD")
        self.browser = None
        self.context = None
        self.page = None
        self.playwright = None

    def start(self):
        self.playwright = sync_playwright().start()
        print("Launching browser...")
        self.browser = self.playwright.chromium.launch(headless=True)
        self.context = self.browser.new_context(
            user_agent='Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36'
        )
        self.page = self.context.new_page()

    def stop(self):
        if self.browser:
            self.browser.close()
        if self.playwright:
            self.playwright.stop()

    def login(self):
        if not self.email or not self.password:
            print("Error: MOODLE_EMAIL and MOODLE_PASSWORD must be set in .env file.")
            return False

        try:
            print("Navigating to Monash Moodle (https://learning.monash.edu/my/)")
            self.page.goto("https://learning.monash.edu/my/", timeout=60000)

            # --- Login Logic (Kept from previous version) ---
            print("Waiting for login page...")
            email_selector = 'input[placeholder*="Monash email address"], input[placeholder*="Sign in"], input[type="email"], input[name="username"], input[type="text"]'
            
            try:
                self.page.wait_for_selector(email_selector, state="visible", timeout=30000)
                print(f"Entering email for {self.email}...")
                self.page.locator(email_selector).first.fill(self.email)
            except Exception as e:
                print("Could not find email input.")
                raise e
            
            print("Clicking Next...")
            next_button_selector = 'input[type="submit"][value="Next"], button:has-text("Next"), input[type="submit"]'
            if self.page.is_visible(next_button_selector):
                self.page.click(next_button_selector)
            else:
                self.page.press('input[type="email"], input[name="username"]', 'Enter')
            
            print("Entering password...")
            self.page.wait_for_selector('input[type="password"]', state="visible", timeout=10000)
            self.page.fill('input[type="password"]', self.password)
            
            submit_button = self.page.query_selector('input[type="submit"], button[type="submit"]')
            if submit_button:
                submit_button.click()
            else:
                self.page.press('input[type="password"]', 'Enter')

            # --- MFA Handling ---
            print("Checking for MFA requirements...")
            self.page.wait_for_timeout(3000)

            if "login" in self.page.url or "okta" in self.page.url:
                if self.page.is_visible("text=Select from the following options") or self.page.is_visible("text=Verify it's you with a security method"):
                    print("MFA Method selection screen detected.")
                    push_elements = self.page.locator("div", has=self.page.locator("text=Get a push notification"))
                    
                    if push_elements.count() > 0 and push_elements.first.is_visible():
                        print("Found 'Get a push notification' option. Attempting to click 'Select'...")
                        try:
                            # Robust locator: aka get_by_role("link", name="Select to get a push")
                            select_button = self.page.get_by_role("link", name="Select to get a push")
                            if select_button.is_visible():
                                select_button.click(force=True, timeout=5000)
                            else:
                                print("Robust 'Select' button not found, trying fallback...")
                                select_button_fallback = push_elements.first.locator("text=Select")
                                if select_button_fallback.is_visible():
                                    select_button_fallback.first.click(force=True, timeout=5000)
                                else:
                                    print("'Select' text not found, clicking the container...")
                                    push_elements.first.click(force=True)
                        except Exception as e:
                            print(f"Error clicking push option: {e}")
                            push_elements.first.click(force=True)
                        
                        print("Clicked push notification option. Waiting for challenge code...")
                        try:
                            challenge_selector = '.challenge-number, [data-se="challenge-number"], .phone-number'
                            self.page.wait_for_selector(challenge_selector, timeout=10000)
                            challenge_code = self.page.locator(challenge_selector).first.inner_text()
                            print("\n" + "#"*40)
                            print(f"  MFA CHALLENGE CODE: {challenge_code}")
                            print("#"*40 + "\n")
                        except:
                            print("Challenge code not detected automatically (or not required).")

            print("Waiting for Moodle Dashboard...")
            self.page.wait_for_url("**/my/**", timeout=60000)
            print("Successfully logged in!")
            return True

        except Exception as e:
            print(f"Login failed: {e}")
            self.page.screenshot(path="login_failed.png")
            return False

    def get_dashboard_tasks(self):
        print("\n" + "="*50)
        print("UPCOMING TASKS (Dashboard)")
        print("="*50)
        
        # Interact with filters to ensure tasks are loaded
        try:
            print("Attempting to load all upcoming tasks...")
            self.page.locator('[data-region="day-filter"] button').click() # Open filter dropdown
            self.page.locator('[data-filtername="all"]').click() # Click 'All'
            self.page.wait_for_load_state('networkidle', timeout=10000) # Wait for network to be idle
            # Wait for either events to appear or the 'no events' message to confirm loading is complete
            self.page.wait_for_selector('[data-region="event-list-item"], [data-region="no-events-empty-message"]', timeout=10000)
        except Exception as e:
            print(f"Could not interact with task filters or no events loaded: {e}")

        content = self.page.content()
        soup = BeautifulSoup(content, 'html.parser')
        
        tasks = []
        # Moodle 4.x Timeline items
        event_items = soup.select('[data-region="event-list-item"]')
        
        for item in event_items:
            title_el = item.select_one('h6, .event-name')
            time_el = item.select_one('small, .date')
            course_el = item.select_one('.text-truncate') # Often contains course name
            
            title = title_el.get_text(strip=True) if title_el else "Unknown Task"
            due_date = time_el.get_text(strip=True) if time_el else "No date"
            course = course_el.get_text(strip=True) if course_el else ""
            
            tasks.append(f"[{due_date}] {title} ({course})")

        if tasks:
            for t in tasks:
                print(t)
        else:
            print("No upcoming tasks visible in the immediate timeline.")

    def get_courses_and_grades(self):
        print("\n" + "="*50)
        print("COURSES & GRADES")
        print("="*50)


        # 1. Identify Courses on Dashboard
        content = self.page.content()
        soup = BeautifulSoup(content, 'html.parser')
        # Now use the correct selector found in debug_dashboard_courses.html
        course_cards = soup.select('section.block_myoverview .card.course-card')
        courses = []
        
        for card in course_cards:
            link_el = card.select_one('a.coursename')
            
            if link_el:
                name_span = link_el.select_one('.multiline span[aria-hidden="true"]')
                name = name_span.get_text(strip=True) if name_span else link_el.get_text(strip=True)
                url = link_el.get('href')
                
                progress_el = card.select_one('.progress-text span:not(.sr-only)')
                progress = progress_el.get_text(strip=True) if progress_el else "N/A"
                
                courses.append({'name': name, 'url': url, 'progress': progress})

        if not courses:
            print("No courses found on dashboard.")
            return

        print(f"Found {len(courses)} courses. Analyzing grades...\n")

        # 2. Iterate and Scrape Grades
        for course in courses:
            print(f"Processing: {course['name']}")
            try:
                self.page.goto(course['url'], timeout=30000)
                self.page.wait_for_load_state('domcontentloaded') # Ensure page is loaded
                
                # Try to find "Grades" link
                # Common locations: Secondary nav, or drawer
                grades_url = None
                
                # Strategy 1: Look for "Grades" text in links
                try:
                    grades_link = self.page.locator('a:has-text("Grades")').first
                    if grades_link.is_visible():
                        grades_url = grades_link.get_attribute('href')
                except:
                    pass

                # Strategy 2: Look for data-key="grades" (common in Boost theme)
                if not grades_url:
                    try:
                        grades_link = self.page.locator('[data-key="grades"] a').first
                        if grades_link.is_visible():
                            grades_url = grades_link.get_attribute('href')
                    except:
                        pass
                
                if not grades_url:
                    try:
                        # Strategy 3: Look for links with "grade/report" in href (more generic)
                        grades_link = self.page.locator('a[href*="grade/report"]').first
                        if grades_link.is_visible():
                            grades_url = grades_link.get_attribute('href')
                    except:
                        pass
                
                if grades_url:
                    self.page.goto(grades_url, timeout=30000)
                    self._scrape_grades_table()
                else:
                    print("  [!] Could not find 'Grades' link for this course.")

            except Exception as e:
                print(f"  [Error processing course] {e}")
            
            print("-" * 30)

    def _scrape_grades_table(self):
        # Wait for table
        try:
            self.page.wait_for_selector('table.user-grade, table.generaltable', timeout=5000)
        except:
            print("  No grade table found.")
            return

        content = self.page.content()
        soup = BeautifulSoup(content, 'html.parser')
        
        # Moodle grade tables can vary. We look for the main one.
        table = soup.select_one('table.user-grade') or soup.select_one('table.generaltable')
        
        if not table:
            print("  No grade table structure recognized.")
            return

        rows = table.select('tbody tr')
        print(f"  Found {len(rows)} grade items.")
        
        for row in rows:
            # Skip hidden rows or rows that are clearly not individual grade items
            if row.has_attr('class') and ('hidden' in row['class'] or 'summary' in row['class'] or 'category' in row['class']):
                continue

            item_name_el = row.select_one('.item, th.item, .column-itemname')
            grade_el = row.select_one('.column-grade, .grade')
            range_el = row.select_one('.column-range, .range')
            percent_el = row.select_one('.column-percentage, .percentage')
            feedback_el = row.select_one('.column-feedback, .feedback')

            if item_name_el:
                name = item_name_el.get_text(strip=True)
                grade = grade_el.get_text(strip=True) if grade_el else "N/A"
                range_val = range_el.get_text(strip=True) if range_el else "N/A"
                percent = percent_el.get_text(strip=True) if percent_el else "N/A"
                
                # Print only if item name is found, regardless of grade presence
                if name:
                    grade_info = f"Grade: {grade}"
                    if percent != "N/A":
                        grade_info += f" ({percent})"
                    if range_val != "N/A":
                        grade_info += f" (Range: {range_val})"
                    
                    print(f"  * {name}: {grade_info}")

        # Try to find overall course grade (often in a summary row or a specific element)
        overall_grade_el = soup.select_one('.gradepassfail, .total_grade_item')
        if overall_grade_el:
            overall_grade = overall_grade_el.get_text(strip=True)
            print(f"  Overall Course Grade: {overall_grade}")


def main():
    scraper = MoodleScraper()
    scraper.start()
    if scraper.login():
        scraper.get_dashboard_tasks()
        scraper.get_courses_and_grades()
    scraper.stop()

if __name__ == "__main__":
    main()