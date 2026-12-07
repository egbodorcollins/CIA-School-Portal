# CIA School Portal

A Django web portal for managing student records, academic results, staff workflows, and result publication for CIA School. The application provides separate dashboards and permissions for administrators, class teachers, subject teachers, and students.

## Features

### Student and school administration
- Manage student profiles, class assignments, subjects, and staff accounts.
- Assign teachers to classes or subjects and restrict views and data entry to their responsibilities.
- Review class and student records, subject lists, and class performance analytics.
- Let class teachers request class promotions; administrators review and approve requests, including the selected students.
- Set the active academic year and term for school workflows.

### Results and assessments
- Record academic scores by student, subject, academic year, and term.
- Calculate totals from weighted components: homework (5), class work (10), project (5), first test (10), midterm test (10), and exam (60), for 100 marks.
- Assign letter grades automatically: A (90–100), B (80–89), C (70–79), D (60–69), E (50–59), and F (below 50).
- Record termly behavioral assessments, including character traits, attendance, and remarks.
- Review student results and session summaries; generate PDF report cards and session summary reports.
- Control student access to each term's results. Results become available only when both fee clearance and result approval are recorded.

### Communication and account support
- Publish announcements for everyone, staff, role groups, specific classes, or selected users.
- Allow users to submit password reset requests for administrator review.
- Provide authenticated password changes and role-based access to portal areas.

## Roles

| Role | Main capabilities |
| --- | --- |
| Administrator | Manage students, staff, classes, subjects, academic settings, announcements, promotions, password reset requests, and result publication. |
| Class teacher | Manage assigned-class students, enter academic and behavioral assessments, review class results and analytics, and request promotions. |
| Subject teacher | Work with assigned subjects and students, enter academic scores, and view subject analytics and results. |
| Student | View their dashboard and published results, and download available report cards. |

## Technology

- Python and Django
- SQLite for local development; PostgreSQL is supported through `DATABASE_URL` (including Supabase PostgreSQL connection strings)
- Django templates, CSS, and JavaScript
- ReportLab for PDF reports
- OpenPyXL and pandas for spreadsheet-related utilities
- WhiteNoise for static files and Gunicorn for deployment
- Optional Sentry error monitoring via `SENTRY_DSN`

## Setup

### Requirements

- Python 3.8 or later
- pip

### Run locally

1. Clone the repository and enter its directory:

   ```bash
   git clone https://github.com/egbodorcollins/CIA-School-Portal.git
   cd CIA-School-Portal
   ```

2. Create and activate a virtual environment:

   ```bash
   python -m venv venv
   # Windows PowerShell
   .\venv\Scripts\Activate.ps1
   # macOS/Linux
   source venv/bin/activate
   ```

3. Install dependencies:

   ```bash
   pip install -r requirements.txt
   ```

4. Create a `.env` file in the project root. At minimum, set a secret key. For local development, SQLite is the default database when `DATABASE_URL` is omitted:

   ```env
   SECRET_KEY=replace-with-a-long-random-secret
   DEBUG=True
   ALLOWED_HOSTS=localhost,127.0.0.1
   # Optional; omit to use the local db.sqlite3 file
   # DATABASE_URL=postgresql://USER:PASSWORD@HOST:5432/DATABASE
   # SENTRY_DSN=
   ```

   `SECRET_KEY` is required. For PostgreSQL, set `DATABASE_URL`; configure `DATABASE_SSL_REQUIRE` as appropriate for the database provider.

5. Apply migrations and create an administrator account:

   ```bash
   python manage.py migrate
   python manage.py createsuperuser
   ```

6. Start the development server:

   ```bash
   python manage.py runserver
   ```

   Open `http://127.0.0.1:8000/`. The Django administration site is at `http://127.0.0.1:8000/admin/`.

## Common management commands

Create standardized subject records for classes and terms:

```bash
python manage.py load_standard_subjects
# Optionally limit to a class code, e.g. B1, or update existing names:
python manage.py load_standard_subjects --class B1 --force
```

Calculate stored session averages from available term grades:

```bash
python manage.py compute_session_averages
python manage.py compute_session_averages --class B1 --academic-year 2025/2026
```

Create a compressed JSON backup of users and portal data (the newest 30 backups are retained by default):

```bash
python manage.py backup_database
python manage.py backup_database --keep 90
```

Backups are written to `backups/`. Restore one with Django's fixture loader:

```bash
python manage.py loaddata backups/portal_backup_YYYYMMDD_HHMMSS.json.gz
```

Keep backups in a separate secure location as well. Database-specific backup and restore procedures may be preferable for large production databases.

## Data model overview

The `grades` application contains the portal's main records:

- **Student** and **Subject**: student identity, class, enrollment, and subject catalog.
- **Profile**: role, assigned class, and assigned subjects for a Django user.
- **Grade**: component scores, calculated total and letter grade, academic year, term, and remarks.
- **BehavioralGrade**: termly behavioral traits, attendance, and remarks.
- **TermSetting**: the active academic year and term.
- **ResultPublication**: per-student fee clearance and result approval state for a term.
- **ClassPromotionRequest**: selected-student promotion requests and review status.
- **Announcement**, **PasswordResetRequest**, and **Activity**: portal communication, account support, and recorded activity.

Academic years use the `YYYY/YYYY` format, such as `2025/2026`. Terms are first, second, and third term, with a session period available for aggregate results.

## Project layout

```text
school_portal/       Django project settings and URL configuration
grades/              Portal app: models, views, forms, templates, static files, migrations
grades/management/   Database backup and academic data commands
graphic/             Additional static assets
import_grades.py     Grade import utility
import_teachers.py   Teacher import utility
manage.py            Django management entry point
requirements.txt     Python dependencies
```

## Deployment notes

For a production deployment, provide a strong `SECRET_KEY`, set `DEBUG=False`, configure `ALLOWED_HOSTS`, and set a production `DATABASE_URL`. Run migrations and `collectstatic` during deployment, serve the application with a WSGI server such as Gunicorn, and use HTTPS. Configure backups and monitoring for the deployment environment. Do not commit `.env` files or production credentials.

## License

No license file is currently included in this repository. Contact the project owner for licensing terms.
