from datetime import datetime, timezone as dt_timezone
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.test import TestCase, override_settings
from django.urls import reverse

from .forms import AUTO_STUDENT_PASSWORD, StudentSignUpForm, enroll_student_in_standard_subjects, generate_student_id
from .models import Announcement, BehavioralGrade, ClassPromotionRequest, Grade, Profile, ResultPublication, Student, Subject, TermSetting
from .views import _head_teacher_comment, _session_summary_for_student


class LoginTests(TestCase):
    def test_username_login_is_case_insensitive(self):
        User.objects.create_user(username='CIA/J12026/0001', password='pass12345')

        response = self.client.post(
            reverse('login'),
            {'username': 'cia/j12026/0001', 'password': 'pass12345'},
        )

        self.assertRedirects(response, reverse('home'))
        self.assertEqual(int(self.client.session['_auth_user_id']), User.objects.get(username='CIA/J12026/0001').pk)

    def test_default_password_login_redirects_to_password_change(self):
        User.objects.create_user(username='CIA/B52026/0001', password=AUTO_STUDENT_PASSWORD)

        response = self.client.post(
            reverse('login'),
            {'username': 'CIA/B52026/0001', 'password': AUTO_STUDENT_PASSWORD},
        )

        self.assertRedirects(response, reverse('password_change'))

    def test_non_default_password_login_redirects_home(self):
        User.objects.create_user(username='teacher', password='pass12345')

        response = self.client.post(
            reverse('login'),
            {'username': 'teacher', 'password': 'pass12345'},
        )

        self.assertRedirects(response, reverse('home'))


class StudentRegistrationTests(TestCase):
    def setUp(self):
        self.form_data = {
            'first_name': 'Jane',
            'other_names': 'Amaka',
            'last_name': 'Doe',
            'class_name': 'Nursery 2',
            'nationality': 'Nigeria',
            'state_of_origin': 'Abuja',
            'club_and_society': '',
            'date_of_birth': '2010-05-01',
            'password1': 'Strongpass123!',
            'password2': 'Strongpass123!',
        }

    @patch('grades.forms.timezone.now')
    def test_signup_creates_user_and_student_with_generated_id(self, mock_now):
        mock_now.return_value = datetime(2026, 4, 27, tzinfo=dt_timezone.utc)
        form = StudentSignUpForm(data=self.form_data)

        self.assertTrue(form.is_valid(), form.errors)
        user = form.save()

        self.assertEqual(user.username, 'CIA/N22026/0001')
        self.assertTrue(User.objects.filter(username='CIA/N22026/0001').exists())
        self.assertTrue(Student.objects.filter(student_id='CIA/N22026/0001', class_name='Nursery 2', other_names='Amaka').exists())

    @patch('grades.forms.timezone.now')
    def test_student_names_are_saved_in_sentence_case(self, mock_now):
        mock_now.return_value = datetime(2026, 4, 27, tzinfo=dt_timezone.utc)
        form = StudentSignUpForm(data={
            **self.form_data,
            'first_name': 'jOHN',
            'other_names': 'mARY aNNE',
            'last_name': 'doe',
        })

        self.assertTrue(form.is_valid(), form.errors)
        user = form.save()

        self.assertEqual(user.first_name, 'John')
        self.assertEqual(user.last_name, 'Doe')
        student = Student.objects.get(student_id=user.username)
        self.assertEqual(student.first_name, 'John')
        self.assertEqual(student.other_names, 'Mary Anne')
        self.assertEqual(student.last_name, 'Doe')

    def test_duplicate_student_name_in_same_class_is_rejected(self):
        Student.objects.create(
            student_id='CIA/N22026/0001',
            first_name='John',
            last_name='Doe',
            class_name='Nursery 2',
        )

        form = StudentSignUpForm(data={
            **self.form_data,
            'first_name': 'john',
            'last_name': 'doe',
            'class_name': 'Nursery 2',
        })

        self.assertFalse(form.is_valid())
        self.assertIn('__all__', form.errors)
        self.assertEqual(Student.objects.filter(first_name='John', last_name='Doe', class_name='Nursery 2').count(), 1)

    def test_student_signup_form_collects_other_names_not_sport_house(self):
        form = StudentSignUpForm()

        self.assertIn('other_names', form.fields)
        self.assertFalse(form.fields['other_names'].required)
        self.assertNotIn('sport_house', form.fields)

    @patch('grades.forms.timezone.now')
    def test_generated_student_id_increments_hex_sequence(self, mock_now):
        mock_now.return_value = datetime(2026, 4, 27, tzinfo=dt_timezone.utc)
        Student.objects.create(
            student_id='CIA/B52026/0001',
            first_name='Existing',
            last_name='Student',
            class_name='Basic 5',
        )

        generated_id = generate_student_id('Basic 5')

        self.assertEqual(generated_id, 'CIA/B52026/0002')

    def test_unsupported_class_name_is_rejected(self):
        form = StudentSignUpForm(data={**self.form_data, 'class_name': 'Form 10'})

        self.assertFalse(form.is_valid())
        self.assertIn('class_name', form.errors)

    def test_generate_student_id_rejects_unknown_class(self):
        with self.assertRaises(ValidationError):
            generate_student_id('Unknown Class')

    @patch('grades.forms.timezone.now')
    def test_preschool_class_teacher_can_register_student(self, mock_now):
        mock_now.return_value = datetime(2026, 4, 27, tzinfo=dt_timezone.utc)
        teacher = User.objects.create_user(username='preschoolteacher', password='pass12345')
        teacher.profile.role = Profile.ROLE_CLASS_TEACHER
        teacher.profile.assigned_class = 'Pre-School'
        teacher.profile.save()
        self.client.login(username='preschoolteacher', password='pass12345')

        response = self.client.post(reverse('register_student'), data={
            'first_name': 'Tomi',
            'last_name': 'Ade',
            'nationality': 'Nigeria',
            'state_of_origin': 'Abuja',
            'club_and_society': '',
            'date_of_birth': '2021-05-01',
        }, follow=True)

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Student profile created successfully')
        self.assertTrue(Student.objects.filter(
            student_id='CIA/PS2026/0001',
            first_name='Tomi',
            last_name='Ade',
            class_name='Pre-School',
        ).exists())


class PortalRenderingTests(TestCase):
    def setUp(self):
        self.staff_user = User.objects.create_user(
            username='teacher',
            password='pass12345',
            first_name='Grace',
            last_name='Hopper',
        )
        self.staff_user.is_staff = True
        self.staff_user.save()

    def test_teacher_dashboard_uses_base_template(self):
        self.client.login(username='teacher', password='pass12345')

        response = self.client.get(reverse('teacher_dashboard'))

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'grades/base.html')
        self.assertContains(response, 'Teacher Dashboard')
        self.assertContains(response, 'Grace Hopper')
        self.assertContains(response, 'account-avatar')
        self.assertContains(response, 'Change Password')
        self.assertContains(response, 'Log Out')
        self.assertContains(response, 'Term: First Term')
        self.assertContains(response, 'Date:')

    def test_teacher_dashboard_links_to_promotion_tool_for_staff(self):
        self.client.login(username='teacher', password='pass12345')

        response = self.client.get(reverse('teacher_dashboard'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Request Promotion')
        self.assertContains(response, f"{reverse('manage_students')}#end-of-year-promotion")

    def test_class_teacher_can_add_custom_subject_for_assigned_class(self):
        TermSetting.objects.create(current_term='first_term')
        student = Student.objects.create(
            student_id='CIA/S12026/0001',
            first_name='Ada',
            last_name='King',
            class_name='SSS 1',
        )
        other_student = Student.objects.create(
            student_id='CIA/S22026/0001',
            first_name='Ben',
            last_name='Stone',
            class_name='SSS 2',
        )
        teacher = User.objects.create_user(username='sss1teacher', password='pass12345')
        teacher.profile.role = Profile.ROLE_CLASS_TEACHER
        teacher.profile.assigned_class = 'SSS 1'
        teacher.profile.save()
        self.client.login(username='sss1teacher', password='pass12345')

        response = self.client.post(reverse('manage_class_subjects'), {
            'class_name': 'SSS 2',
            'name': 'Literature',
            'abbreviation': 'lit',
        })

        self.assertEqual(response.status_code, 302)
        subjects = list(Subject.objects.filter(code__in=['LIT S11', 'LIT S12', 'LIT S13']).order_by('code'))
        self.assertEqual(len(subjects), 3)
        self.assertEqual(set(student.subjects.all()), set(subjects))
        self.assertFalse(other_student.subjects.exists())
        self.assertFalse(Subject.objects.filter(code__startswith='LIT S2').exists())

        dashboard = self.client.get(reverse('teacher_dashboard'))
        self.assertContains(dashboard, 'Manage Class Subjects')
        self.assertContains(dashboard, 'Literature')

        score_entry = self.client.get(reverse('enter_academic_scores'), {'student': student.pk})
        self.assertIn(subjects[0], list(score_entry.context['subject_options']))

        future_student = Student.objects.create(
            student_id='CIA/S12026/0002',
            first_name='Mina',
            last_name='Lee',
            class_name='SSS 1',
        )
        enroll_student_in_standard_subjects(future_student)
        self.assertEqual(set(future_student.subjects.all()), set(subjects))

    def test_set_current_term_redirects_to_admin_dashboard(self):
        self.client.login(username='teacher', password='pass12345')

        response = self.client.get(reverse('set_current_term'))

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, reverse('admin:grades_termsetting_changelist'))

    def test_admin_dashboard_links_to_promotion_tool(self):
        admin_user = User.objects.create_superuser(
            username='superadmin',
            password='pass12345',
            email='admin@example.com',
        )
        self.client.login(username=admin_user.username, password='pass12345')

        response = self.client.get(reverse('admin:index'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'End-of-Year Student Promotion Approvals')
        self.assertContains(response, f"{reverse('manage_students')}#end-of-year-promotion")

    def test_admin_dashboard_uses_portal_shell_navigation(self):
        admin_user = User.objects.create_superuser(
            username='portaladminshell',
            password='pass12345',
            email='portaladminshell@example.com',
        )
        self.client.login(username=admin_user.username, password='pass12345')

        response = self.client.get(reverse('admin_dashboard'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Portal Overview')
        self.assertContains(response, 'Global search')
        self.assertContains(response, 'Classes')
        self.assertContains(response, 'Results status')
        self.assertNotContains(response, 'site-header')
        self.assertNotContains(response, 'site-footer')

    def test_admin_index_uses_portal_shell_navigation(self):
        admin_user = User.objects.create_superuser(
            username='portaladminindex',
            password='pass12345',
            email='portaladminindex@example.com',
        )
        self.client.login(username=admin_user.username, password='pass12345')

        response = self.client.get(reverse('admin:index'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'portal-sidebar')
        self.assertContains(response, 'Global search')
        self.assertContains(response, 'Headteacher Portal')
        self.assertNotContains(response, 'site-header')
        self.assertNotContains(response, 'site-footer')

    def test_portal_admin_header_links_to_result_releases(self):
        admin_user = User.objects.create_user(username='portaladmin', password='pass12345')
        admin_user.profile.role = Profile.ROLE_ADMIN
        admin_user.profile.save()
        self.client.login(username='portaladmin', password='pass12345')

        response = self.client.get(reverse('result_publications'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Result Releases')
        self.assertContains(response, reverse('result_publications'))
        self.assertNotContains(response, reverse('admin:index'))

    def test_result_release_page_updates_fee_and_approval(self):
        admin_user = User.objects.create_user(username='portaladmin', password='pass12345')
        admin_user.profile.role = Profile.ROLE_ADMIN
        admin_user.profile.save()
        student = Student.objects.create(
            student_id='CIA/B52026/0001',
            first_name='Gabriel',
            last_name='Zion',
            class_name='Basic 5',
        )
        self.client.login(username='portaladmin', password='pass12345')

        response = self.client.post(reverse('result_publications'), {
            'academic_year': '2025/2026',
            'term': 'second_term',
            'class': 'Basic 5',
            'student_pks': [student.pk],
            f'fee_cleared_{student.pk}': 'on',
            f'results_approved_{student.pk}': 'on',
        }, follow=True)

        publication = ResultPublication.objects.get(
            student=student,
            academic_year='2025/2026',
            term='second_term',
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Result release settings updated for 1 student')
        self.assertTrue(publication.is_fee_cleared)
        self.assertTrue(publication.is_results_approved)
        self.assertEqual(publication.approved_by, admin_user)
        self.assertIsNotNone(publication.approved_at)
        self.assertTrue(publication.is_available)

    def test_student_cannot_access_result_release_page(self):
        student_user = User.objects.create_user(username='CIA/B52026/0001', password='pass12345')
        student_user.profile.role = Profile.ROLE_STUDENT
        student_user.profile.save()
        self.client.login(username='CIA/B52026/0001', password='pass12345')

        response = self.client.get(reverse('result_publications'))

        self.assertEqual(response.status_code, 302)

    def test_admin_can_publish_class_announcement(self):
        admin_user = User.objects.create_user(username='portaladmin', password='pass12345')
        admin_user.profile.role = Profile.ROLE_ADMIN
        admin_user.profile.save()
        self.client.login(username='portaladmin', password='pass12345')

        response = self.client.post(reverse('manage_announcements'), {
            'title': 'Basic 5 PTA Meeting',
            'body': 'Parents and students should prepare for the meeting.',
            'audience': Announcement.AUDIENCE_CLASSES,
            'target_classes': ['Basic 5'],
            'is_active': 'on',
        }, follow=True)

        self.assertEqual(response.status_code, 200)
        announcement = Announcement.objects.get(title='Basic 5 PTA Meeting')
        self.assertEqual(announcement.created_by, admin_user)
        self.assertEqual(announcement.target_classes, ['Basic 5'])
        self.assertContains(response, 'Announcement published successfully')

    def test_class_announcement_is_visible_only_to_target_class_student(self):
        target_user = User.objects.create_user(username='CIA/B52026/0001', password='pass12345')
        target_user.profile.role = Profile.ROLE_STUDENT
        target_user.profile.save()
        other_user = User.objects.create_user(username='CIA/B42026/0001', password='pass12345')
        other_user.profile.role = Profile.ROLE_STUDENT
        other_user.profile.save()
        Student.objects.create(student_id='CIA/B52026/0001', first_name='Ada', last_name='King', class_name='Basic 5')
        Student.objects.create(student_id='CIA/B42026/0001', first_name='Ben', last_name='Stone', class_name='Basic 4')
        Announcement.objects.create(
            title='Basic 5 Only',
            body='This is for Basic 5.',
            audience=Announcement.AUDIENCE_CLASSES,
            target_classes=['Basic 5'],
        )

        self.client.login(username='CIA/B52026/0001', password='pass12345')
        response = self.client.get(reverse('student_dashboard'))
        self.assertContains(response, 'Basic 5 Only')

        self.client.logout()
        self.client.login(username='CIA/B42026/0001', password='pass12345')
        response = self.client.get(reverse('student_dashboard'))
        self.assertNotContains(response, 'Basic 5 Only')

    def test_individual_announcement_is_visible_to_named_user(self):
        teacher = User.objects.create_user(username='teacherone', password='pass12345')
        teacher.profile.role = Profile.ROLE_CLASS_TEACHER
        teacher.profile.assigned_class = 'Basic 5'
        teacher.profile.save()
        other_teacher = User.objects.create_user(username='teachertwo', password='pass12345')
        other_teacher.profile.role = Profile.ROLE_CLASS_TEACHER
        other_teacher.profile.assigned_class = 'Basic 4'
        other_teacher.profile.save()
        announcement = Announcement.objects.create(
            title='Private Staff Notice',
            body='For one teacher.',
            audience=Announcement.AUDIENCE_INDIVIDUALS,
        )
        announcement.target_users.add(teacher)

        self.client.login(username='teacherone', password='pass12345')
        response = self.client.get(reverse('teacher_dashboard'))
        self.assertContains(response, 'Private Staff Notice')

        self.client.logout()
        self.client.login(username='teachertwo', password='pass12345')
        response = self.client.get(reverse('teacher_dashboard'))
        self.assertNotContains(response, 'Private Staff Notice')

    def test_password_change_page_renders(self):
        self.client.login(username='teacher', password='pass12345')

        response = self.client.get(reverse('password_change'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Change Password')

    def test_register_student_page_renders(self):
        self.client.login(username='teacher', password='pass12345')

        response = self.client.get(reverse('register_student'))

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'grades/register_student.html')
        self.assertContains(response, 'Register New Student')

    @override_settings(DEBUG=True)
    def test_127_home_redirects_to_localhost(self):
        response = self.client.get('/', HTTP_HOST='127.0.0.1:8000')

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response['Location'], 'http://localhost:8000/')

    def test_register_student_invalid_post_renders_errors(self):
        self.client.login(username='teacher', password='pass12345')

        response = self.client.post(reverse('register_student'), data={})

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'grades/register_student.html')
        self.assertContains(response, 'This field is required')

    @patch('grades.forms.timezone.now')
    def test_register_student_valid_post_creates_profile(self, mock_now):
        mock_now.return_value = datetime(2026, 4, 27, tzinfo=dt_timezone.utc)
        self.client.login(username='teacher', password='pass12345')

        response = self.client.post(reverse('register_student'), data={
            'first_name': 'Mary',
            'last_name': 'Adewale',
            'class_name': 'Basic 5',
            'nationality': 'Nigeria',
            'state_of_origin': 'Lagos',
            'club_and_society': '',
            'date_of_birth': '2011-01-01',
        }, follow=True)

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Student profile created successfully')
        self.assertTrue(Student.objects.filter(student_id='CIA/B52026/0001', first_name='Mary', last_name='Adewale').exists())
        self.assertTrue(User.objects.filter(username='CIA/B52026/0001').exists())
        self.assertTrue(User.objects.get(username='CIA/B52026/0001').check_password(AUTO_STUDENT_PASSWORD))

    def test_behavioral_assessment_template_renders_real_fields(self):
        self.client.login(username='teacher', password='pass12345')

        response = self.client.get(reverse('enter_behavioral_assessments'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Punctuality')
        self.assertContains(response, 'Relationship with Staff')
        self.assertContains(response, 'Times Present')
        self.assertContains(response, 'Class Teacher Comment')
        self.assertNotContains(response, 'behavioral_score')

    def test_behavioral_edit_form_loads_existing_values(self):
        TermSetting.objects.create(current_academic_year='2025/2026', current_term='first_term')
        teacher = User.objects.create_user(username='basic5teacher', password='pass12345')
        teacher.profile.role = Profile.ROLE_CLASS_TEACHER
        teacher.profile.assigned_class = 'Basic 5'
        teacher.profile.save()
        student = Student.objects.create(
            student_id='CIA/B52026/0001',
            first_name='Ada',
            last_name='King',
            class_name='Basic 5',
        )
        BehavioralGrade.objects.create(
            student=student,
            academic_year='2025/2026',
            term='first_term',
            punctuality='A',
            relationship_with_staff='B',
            politeness='A',
            neatness='B',
            co_operation='A',
            obedience='B',
            attentiveness='A',
            adjustment_in_school='B',
            relationship_with_peers='A',
            times_present=42,
            remarks='Strong participation.',
        )
        self.client.login(username='basic5teacher', password='pass12345')

        response = self.client.get(reverse('enter_behavioral_assessments'), {'student': student.pk})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['form'].instance.student, student)
        self.assertContains(response, 'value="42"')
        self.assertContains(response, 'Strong participation.')
        self.assertContains(response, 'Selected Student')

    def test_behavioral_update_edits_existing_record(self):
        TermSetting.objects.create(current_academic_year='2025/2026', current_term='first_term')
        teacher = User.objects.create_user(username='basic5teacher', password='pass12345')
        teacher.profile.role = Profile.ROLE_CLASS_TEACHER
        teacher.profile.assigned_class = 'Basic 5'
        teacher.profile.save()
        student = Student.objects.create(
            student_id='CIA/B52026/0001',
            first_name='Ada',
            last_name='King',
            class_name='Basic 5',
        )
        BehavioralGrade.objects.create(
            student=student,
            academic_year='2025/2026',
            term='first_term',
            punctuality='A',
            relationship_with_staff='B',
            politeness='A',
            neatness='B',
            co_operation='A',
            obedience='B',
            attentiveness='A',
            adjustment_in_school='B',
            relationship_with_peers='A',
            times_present=42,
            remarks='Strong participation.',
        )
        self.client.login(username='basic5teacher', password='pass12345')

        response = self.client.post(reverse('enter_behavioral_assessments'), {
            'student': student.pk,
            'punctuality': 'A',
            'relationship_with_staff': 'B',
            'politeness': 'A',
            'neatness': 'B',
            'co_operation': 'A',
            'obedience': 'B',
            'attentiveness': 'A',
            'adjustment_in_school': 'B',
            'relationship_with_peers': 'A',
            'times_present': 47,
            'remarks': 'Updated attendance only.',
        }, follow=True)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(BehavioralGrade.objects.filter(student=student, academic_year='2025/2026', term='first_term').count(), 1)
        report = BehavioralGrade.objects.get(student=student, academic_year='2025/2026', term='first_term')
        self.assertEqual(report.punctuality, 'A')
        self.assertEqual(report.relationship_with_staff, 'B')
        self.assertEqual(report.times_present, 47)
        self.assertEqual(report.remarks, 'Updated attendance only.')

    def test_head_teacher_comment_is_based_on_average_grade(self):
        self.assertEqual(_head_teacher_comment(95), 'Excellent result. Keep up the outstanding performance.')
        self.assertEqual(_head_teacher_comment(85), 'Very good result. Keep working hard for excellence.')
        self.assertEqual(_head_teacher_comment(75), 'Good result. More consistent effort will bring higher achievement.')
        self.assertEqual(_head_teacher_comment(65), 'Satisfactory result. Greater focus and regular study are needed.')
        self.assertEqual(_head_teacher_comment(55), 'Fair result. Please improve study habits and seek support.')
        self.assertEqual(_head_teacher_comment(45), 'Poor result. Urgent improvement and close guidance are required.')

    def test_class_analytics_renders_aggregate_sections(self):
        TermSetting.objects.create(current_term='first_term')
        math = Subject.objects.create(code='MAT B51', name='Mathematics')
        english = Subject.objects.create(code='ENG B51', name='English Studies')
        ada = Student.objects.create(student_id='CIA/B52026/0001', first_name='Ada', last_name='King', class_name='Basic 5')
        ben = Student.objects.create(student_id='CIA/B52026/0002', first_name='Ben', last_name='Stone', class_name='Basic 5')
        Grade.objects.create(student=ada, subject=math, term='first_term', homework=5, class_work=10, project=5, first_test=10, midterm_test=10, exam=55)
        Grade.objects.create(student=ada, subject=english, term='first_term', homework=5, class_work=9, project=5, first_test=9, midterm_test=9, exam=50)
        Grade.objects.create(student=ben, subject=math, term='first_term', homework=3, class_work=7, project=4, first_test=7, midterm_test=7, exam=42)
        Grade.objects.create(student=ben, subject=english, term='second_term', homework=2, class_work=6, project=3, first_test=6, midterm_test=6, exam=35)
        self.client.login(username='teacher', password='pass12345')

        response = self.client.get(reverse('class_analytics'), {'class': 'Basic 5'})

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'grades/class_analytics.html')
        self.assertContains(response, 'Class Analytics')
        self.assertContains(response, 'Subject Averages')
        self.assertContains(response, 'Grade Distribution')
        self.assertContains(response, 'Top 5 Students')
        self.assertContains(response, 'Bottom 5 Students')
        self.assertContains(response, 'Current Term vs Previous Terms')
        self.assertContains(response, 'Mathematics')
        self.assertContains(response, 'Ada King')
        self.assertContains(response, 'Ben Stone')

    def test_subject_teacher_dashboard_only_shows_subject_tools_and_rosters(self):
        math = Subject.objects.create(code='MAT B51', name='Mathematics')
        english = Subject.objects.create(code='ENG B51', name='English Studies')
        ada = Student.objects.create(student_id='CIA/B52026/0001', first_name='Ada', last_name='King', class_name='Basic 5')
        ben = Student.objects.create(student_id='CIA/B52026/0002', first_name='Ben', last_name='Stone', class_name='Basic 5')
        ada.subjects.add(math)
        ben.subjects.add(english)
        subject_teacher = User.objects.create_user(username='mathteacher', password='pass12345')
        subject_teacher.profile.role = Profile.ROLE_SUBJECT_TEACHER
        subject_teacher.profile.save()
        subject_teacher.profile.assigned_subjects.add(math)
        self.client.login(username='mathteacher', password='pass12345')

        response = self.client.get(reverse('teacher_dashboard'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Subject Analytics')
        self.assertContains(response, 'Subject Rosters')
        self.assertContains(response, 'Mathematics')
        self.assertContains(response, 'Ada King')
        self.assertNotContains(response, 'Register New Student')
        self.assertNotContains(response, 'Enter Behavioral Assessments')
        self.assertNotContains(response, 'Manage Students')
        self.assertNotContains(response, 'Class Analytics')
        self.assertNotContains(response, 'Ben Stone')

    def test_subject_teacher_score_entry_is_limited_to_selected_subject_students(self):
        TermSetting.objects.create(current_term='first_term')
        math = Subject.objects.create(code='MAT B51', name='Mathematics')
        english = Subject.objects.create(code='ENG B51', name='English Studies')
        ada = Student.objects.create(student_id='CIA/B52026/0001', first_name='Ada', last_name='King', class_name='Basic 5')
        ben = Student.objects.create(student_id='CIA/B52026/0002', first_name='Ben', last_name='Stone', class_name='Basic 5')
        ada.subjects.add(math)
        ben.subjects.add(english)
        subject_teacher = User.objects.create_user(username='mathteacher', password='pass12345')
        subject_teacher.profile.role = Profile.ROLE_SUBJECT_TEACHER
        subject_teacher.profile.save()
        subject_teacher.profile.assigned_subjects.add(math)
        self.client.login(username='mathteacher', password='pass12345')

        response = self.client.get(reverse('enter_academic_scores'), {'subject': math.pk})

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Select Subject')
        self.assertContains(response, 'Selected Subject')
        self.assertContains(response, 'Mathematics')
        self.assertContains(response, 'Ada King')
        self.assertNotContains(response, 'Ben Stone')
        self.assertNotContains(response, 'English Studies')

    def test_subject_teacher_can_update_single_score_without_overwriting_other_components(self):
        TermSetting.objects.create(current_term='first_term')
        math = Subject.objects.create(code='MAT B51', name='Mathematics')
        ada = Student.objects.create(student_id='CIA/B52026/0001', first_name='Ada', last_name='King', class_name='Basic 5')
        ada.subjects.add(math)
        Grade.objects.create(
            student=ada,
            subject=math,
            academic_year='2025/2026',
            term='first_term',
            homework=5,
            class_work=10,
            project=5,
            first_test=10,
            midterm_test=10,
            exam=55,
        )
        subject_teacher = User.objects.create_user(username='mathteacher', password='pass12345')
        subject_teacher.profile.role = Profile.ROLE_SUBJECT_TEACHER
        subject_teacher.profile.save()
        subject_teacher.profile.assigned_subjects.add(math)
        self.client.login(username='mathteacher', password='pass12345')

        response = self.client.post(reverse('enter_academic_scores'), {
            'student': ada.pk,
            'subject': math.pk,
            'exam': '59',
            'homework': '',
            'class_work': '',
            'project': '',
            'first_test': '',
            'midterm_test': '',
            'remarks': '',
        }, follow=True)

        self.assertEqual(response.status_code, 200)
        grade = Grade.objects.get(student=ada, subject=math, academic_year='2025/2026', term='first_term')
        self.assertEqual(grade.homework, 5)
        self.assertEqual(grade.class_work, 10)
        self.assertEqual(grade.project, 5)
        self.assertEqual(grade.first_test, 10)
        self.assertEqual(grade.midterm_test, 10)
        self.assertEqual(grade.exam, 59)
        self.assertEqual(grade.marks, 99)

    def test_class_teacher_edit_score_form_loads_existing_components(self):
        TermSetting.objects.create(current_academic_year='2025/2026', current_term='first_term')
        math = Subject.objects.create(code='MAT B51', name='Mathematics')
        ada = Student.objects.create(student_id='CIA/B52026/0001', first_name='Ada', last_name='King', class_name='Basic 5')
        ada.subjects.add(math)
        Grade.objects.create(
            student=ada,
            subject=math,
            academic_year='2025/2026',
            term='first_term',
            homework=5,
            class_work=10,
            project=5,
            first_test=8,
            midterm_test=9,
            exam=50,
        )
        class_teacher = User.objects.create_user(username='basic5teacher', password='pass12345')
        class_teacher.profile.role = Profile.ROLE_CLASS_TEACHER
        class_teacher.profile.assigned_class = 'Basic 5'
        class_teacher.profile.save()
        self.client.login(username='basic5teacher', password='pass12345')

        response = self.client.get(reverse('enter_academic_scores'), {
            'student': ada.pk,
            'subject': math.pk,
        })

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'value="5.0"')
        self.assertContains(response, 'value="10.0"')
        self.assertContains(response, 'value="8.0"')
        self.assertContains(response, 'value="9.0"')
        self.assertContains(response, 'value="50.0"')

    def test_class_teacher_sees_active_term_subjects_after_term_change(self):
        TermSetting.objects.create(current_academic_year='2025/2026', current_term='second_term')
        first_term_math = Subject.objects.create(code='MAT B51', name='Mathematics')
        second_term_math = Subject.objects.create(code='MAT B52', name='Mathematics')
        Subject.objects.create(code='ENG B52', name='English Studies')
        ada = Student.objects.create(student_id='CIA/B52026/0001', first_name='Ada', last_name='King', class_name='Basic 5')
        ada.subjects.add(first_term_math)
        class_teacher = User.objects.create_user(username='basic5teacher', password='pass12345')
        class_teacher.profile.role = Profile.ROLE_CLASS_TEACHER
        class_teacher.profile.assigned_class = 'Basic 5'
        class_teacher.profile.save()
        self.client.login(username='basic5teacher', password='pass12345')

        response = self.client.get(reverse('enter_academic_scores'), {'student': ada.pk})

        self.assertEqual(response.status_code, 200)
        self.assertIn(second_term_math, list(response.context['subject_options']))
        self.assertContains(response, 'MAT B52')

    def test_subject_teacher_assignment_follows_active_term_subject_variant(self):
        TermSetting.objects.create(current_academic_year='2025/2026', current_term='second_term')
        first_term_math = Subject.objects.create(code='MAT B51', name='Mathematics')
        second_term_math = Subject.objects.create(code='MAT B52', name='Mathematics')
        ada = Student.objects.create(student_id='CIA/B52026/0001', first_name='Ada', last_name='King', class_name='Basic 5')
        subject_teacher = User.objects.create_user(username='mathteacher', password='pass12345')
        subject_teacher.profile.role = Profile.ROLE_SUBJECT_TEACHER
        subject_teacher.profile.save()
        subject_teacher.profile.assigned_subjects.add(first_term_math)
        self.client.login(username='mathteacher', password='pass12345')

        response = self.client.get(reverse('enter_academic_scores'))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['selected_subject'], second_term_math)
        self.assertContains(response, 'Ada King')
        self.assertContains(response, 'MAT B52')

    def test_subject_teacher_analytics_uses_subject_scope(self):
        TermSetting.objects.create(current_term='first_term')
        math = Subject.objects.create(code='MAT B51', name='Mathematics')
        english = Subject.objects.create(code='ENG B51', name='English Studies')
        ada = Student.objects.create(student_id='CIA/B52026/0001', first_name='Ada', last_name='King', class_name='Basic 5')
        ben = Student.objects.create(student_id='CIA/B52026/0002', first_name='Ben', last_name='Stone', class_name='Basic 5')
        ada.subjects.add(math, english)
        ben.subjects.add(english)
        Grade.objects.create(student=ada, subject=math, term='first_term', homework=5, class_work=10, project=5, first_test=10, midterm_test=10, exam=55)
        Grade.objects.create(student=ben, subject=english, term='first_term', homework=3, class_work=7, project=4, first_test=7, midterm_test=7, exam=42)
        subject_teacher = User.objects.create_user(username='mathteacher', password='pass12345')
        subject_teacher.profile.role = Profile.ROLE_SUBJECT_TEACHER
        subject_teacher.profile.save()
        subject_teacher.profile.assigned_subjects.add(math)
        self.client.login(username='mathteacher', password='pass12345')

        response = self.client.get(reverse('class_analytics'), {'subject': math.pk})

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Subject Analytics')
        self.assertContains(response, 'Class Averages')
        self.assertContains(response, 'Subject Average')
        self.assertContains(response, 'Ada King')
        self.assertNotContains(response, 'Class Analytics')
        self.assertNotContains(response, 'Ben Stone')

    def test_student_dashboard_blocks_results_until_fee_and_approval_are_ready(self):
        TermSetting.objects.create(current_academic_year='2025/2026', current_term='second_term')
        student_user = User.objects.create_user(username='CIA/B52026/0001', password='pass12345')
        student_user.profile.role = Profile.ROLE_STUDENT
        student_user.profile.save()
        student = Student.objects.create(
            student_id='CIA/B52026/0001',
            first_name='Gabriel',
            last_name='Zion',
            class_name='Basic 5',
            nationality='Nigeria',
        )
        Subject.objects.create(code='MAT B52', name='Mathematics')
        self.client.login(username='CIA/B52026/0001', password='pass12345')

        response = self.client.get(reverse('student_dashboard'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Results are currently locked')
        self.assertNotContains(response, 'Academic Grades')

    def test_student_report_pdf_generates_printable_result(self):
        TermSetting.objects.create(current_academic_year='2025/2026', current_term='second_term')
        student_user = User.objects.create_user(username='CIA/B52026/0001', password='pass12345')
        student_user.profile.role = Profile.ROLE_STUDENT
        student_user.profile.save()
        student = Student.objects.create(
            student_id='CIA/B52026/0001',
            first_name='Gabriel',
            last_name='Zion',
            class_name='Basic 5',
            nationality='Nigeria',
            state_of_origin='Kogi State',
            club_and_society='Home Makers Club',
        )
        math = Subject.objects.create(code='MAT B52', name='Mathematics')
        english = Subject.objects.create(code='ENG B52', name='English Studies')
        Grade.objects.create(
            student=student,
            subject=math,
            academic_year='2025/2026',
            term='second_term',
            homework=5,
            class_work=10,
            project=5,
            first_test=10,
            midterm_test=10,
            exam=58,
        )
        Grade.objects.create(
            student=student,
            subject=english,
            academic_year='2025/2026',
            term='second_term',
            homework=5,
            class_work=10,
            project=5,
            first_test=10,
            midterm_test=10,
            exam=55,
        )
        BehavioralGrade.objects.create(
            student=student,
            academic_year='2025/2026',
            term='second_term',
            punctuality='A',
            relationship_with_staff='A',
            politeness='A',
            neatness='A',
            co_operation='A',
            obedience='B',
            attentiveness='B',
            adjustment_in_school='A',
            relationship_with_peers='A',
            times_present=108,
            remarks='Keep improving.',
        )
        ResultPublication.objects.create(
            student=student,
            academic_year='2025/2026',
            term='second_term',
            is_fee_cleared=True,
            is_results_approved=True,
        )
        self.client.login(username='CIA/B52026/0001', password='pass12345')

        response = self.client.get(reverse('report_card_pdf'), {
            'academic_year': '2025/2026',
            'term': 'second_term',
        })

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Type'], 'application/pdf')
        self.assertTrue(response.content.startswith(b'%PDF'))
        self.assertIn('CIA-B52026-0001_2025-2026_second_term_report.pdf', response['Content-Disposition'])


class DeleteStudentTests(TestCase):
    def setUp(self):
        self.staff_user = User.objects.create_user(username='teacher', password='pass12345')
        self.staff_user.is_staff = True
        self.staff_user.save()
        self.student = Student.objects.create(
            student_id='CIA/B52026/0001',
            first_name='John',
            last_name='Doe',
            class_name='Basic 5',
        )

    def test_delete_student_requires_post(self):
        self.client.login(username='teacher', password='pass12345')

        response = self.client.get(reverse('delete_student', args=[self.student.student_id]))

        self.assertEqual(response.status_code, 405)
        self.assertTrue(Student.objects.filter(student_id=self.student.student_id).exists())

    def test_delete_student_via_post(self):
        self.client.login(username='teacher', password='pass12345')

        response = self.client.post(reverse('delete_student', args=[self.student.student_id]))

        self.assertEqual(response.status_code, 302)
        self.assertFalse(Student.objects.filter(student_id=self.student.student_id).exists())

    def test_manage_students_page_renders_delete_form_for_slash_ids(self):
        self.client.login(username='teacher', password='pass12345')

        response = self.client.get(reverse('manage_students'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, reverse('delete_student', args=[self.student.student_id]))


class StaffResultsTests(TestCase):
    def setUp(self):
        TermSetting.objects.create(current_academic_year='2025/2026', current_term='third_term')
        self.admin_user = User.objects.create_user(username='portaladmin', password='pass12345')
        self.admin_user.profile.role = Profile.ROLE_ADMIN
        self.admin_user.profile.save()
        self.teacher_user = User.objects.create_user(username='basic5teacher', password='pass12345')
        self.teacher_user.profile.role = Profile.ROLE_CLASS_TEACHER
        self.teacher_user.profile.assigned_class = 'Basic 5'
        self.teacher_user.profile.save()
        self.basic5_student = Student.objects.create(
            student_id='CIA/B52026/0001',
            first_name='John',
            last_name='Doe',
            class_name='Basic 5',
        )
        self.basic4_student = Student.objects.create(
            student_id='CIA/B42026/0001',
            first_name='Jane',
            last_name='Stone',
            class_name='Basic 4',
        )
        self.math = Subject.objects.create(code='MAT B51', name='Mathematics')
        for term, exam in [('first_term', 40), ('second_term', 45), ('third_term', 50)]:
            Grade.objects.create(
                student=self.basic5_student,
                subject=self.math,
                academic_year='2025/2026',
                term=term,
                homework=5,
                class_work=10,
                project=5,
                first_test=10,
                midterm_test=10,
                exam=exam,
            )

    def test_admin_can_filter_and_print_student_results(self):
        self.client.login(username='portaladmin', password='pass12345')

        response = self.client.get(reverse('staff_results'), {
            'class': 'Basic 5',
            'q': 'John',
            'sort': 'average_desc',
        })

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Doe John')
        self.assertNotContains(response, 'Stone Jane')
        self.assertContains(response, reverse('staff_report_pdf', args=[self.basic5_student.pk]))

    def test_class_teacher_result_list_is_limited_to_assigned_class(self):
        self.client.login(username='basic5teacher', password='pass12345')

        response = self.client.get(reverse('staff_results'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Doe John')
        self.assertNotContains(response, 'Stone Jane')

    def test_class_teacher_cannot_print_another_class_result(self):
        self.client.login(username='basic5teacher', password='pass12345')

        response = self.client.get(reverse('staff_report_pdf', args=[self.basic4_student.pk]))

        self.assertEqual(response.status_code, 404)

    def test_staff_session_summary_pdf_generates_from_three_terms(self):
        self.client.login(username='portaladmin', password='pass12345')

        response = self.client.get(reverse('staff_report_pdf', args=[self.basic5_student.pk]), {
            'academic_year': '2025/2026',
            'term': 'session',
        })

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Type'], 'application/pdf')
        self.assertTrue(response.content.startswith(b'%PDF'))
        self.assertIn('CIA-B52026-0001_2025-2026_session_staff_report.pdf', response['Content-Disposition'])

    def test_session_summary_entry_adds_only_missing_term_totals(self):
        second_term_math = Subject.objects.create(code='MAT B52', name='Mathematics')
        self.client.login(username='portaladmin', password='pass12345')

        response = self.client.post(reverse('session_summary_entry', args=[self.basic5_student.pk]), {
            'academic_year': '2025/2026',
            f'total_{second_term_math.pk}_second_term': '88',
        }, follow=True)

        self.assertEqual(response.status_code, 200)
        first_term_grade = Grade.objects.get(
            student=self.basic5_student,
            subject=self.math,
            academic_year='2025/2026',
            term='first_term',
        )
        second_term_grade = Grade.objects.get(
            student=self.basic5_student,
            subject=second_term_math,
            academic_year='2025/2026',
            term='second_term',
        )
        self.assertEqual(first_term_grade.marks, 80)
        self.assertEqual(second_term_grade.marks, 88)
        self.assertEqual(second_term_grade.homework, 0)
        self.assertEqual(second_term_grade.exam, 88)

    def test_session_summary_entry_locks_existing_term_totals(self):
        self.client.login(username='portaladmin', password='pass12345')

        response = self.client.get(reverse('session_summary_entry', args=[self.basic5_student.pk]), {
            'academic_year': '2025/2026',
        })

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Locked')
        self.assertContains(response, 'Mathematics')
        self.assertNotContains(response, f'name="total_{self.math.pk}_first_term"')

    def test_session_summary_groups_term_subject_variants_under_main_subject(self):
        student = Student.objects.create(
            student_id='CIA/B42026/0002',
            first_name='Mira',
            last_name='Stone',
            class_name='Basic 4',
        )
        math_first = Subject.objects.create(code='MAT B41', name='Mathematics')
        math_second = Subject.objects.create(code='MAT B42', name='Mathematics')
        math_third = Subject.objects.create(code='MAT B43', name='Mathematics')
        for subject, term, exam in [
            (math_first, 'first_term', 40),
            (math_second, 'second_term', 45),
            (math_third, 'third_term', 50),
        ]:
            Grade.objects.create(
                student=student,
                subject=subject,
                academic_year='2025/2026',
                term=term,
                homework=5,
                class_work=10,
                project=5,
                first_test=10,
                midterm_test=10,
                exam=exam,
            )

        summary = _session_summary_for_student(student, '2025/2026')

        self.assertEqual(summary['subject_count'], 1)
        self.assertEqual(summary['rows'][0]['subject'], 'Mathematics')
        self.assertEqual(summary['rows'][0]['first_term'], 80)
        self.assertEqual(summary['rows'][0]['second_term'], 85)
        self.assertEqual(summary['rows'][0]['third_term'], 90)


class PromoteClassTests(TestCase):
    def setUp(self):
        self.staff_user = User.objects.create_user(username='admin', password='pass12345')
        self.staff_user.is_staff = True
        self.staff_user.save()
 
        self.teacher_user = User.objects.create_user(username='basic5teacher', password='pass12345')
        self.teacher_user.profile.role = Profile.ROLE_CLASS_TEACHER
        self.teacher_user.profile.assigned_class = 'Basic 5'
        self.teacher_user.profile.save()
 
        TermSetting.objects.create(current_term='first_term')
        self.old_subject = Subject.objects.create(code='ENG B51', name='English Studies')
        self.new_subject = Subject.objects.create(code='ENG J11', name='English Language')
        self.second_new_subject = Subject.objects.create(code='MAT J11', name='Mathematics')
 
        self.student = Student.objects.create(
            student_id='CIA/B52026/0001',
            first_name='John',
            last_name='Doe',
            class_name='Basic 5',
        )
        self.student.subjects.add(self.old_subject)
 
        # A second student who will NOT be selected for promotion
        self.student2 = Student.objects.create(
            student_id='CIA/B52026/0002',
            first_name='Jane',
            last_name='Fail',
            class_name='Basic 5',
        )
        self.student2.subjects.add(self.old_subject)
 
    def test_promote_class_requires_post(self):
        self.client.login(username='admin', password='pass12345')
 
        response = self.client.get(reverse('promote_class'))
 
        self.assertEqual(response.status_code, 405)
        self.student.refresh_from_db()
        self.assertEqual(self.student.class_name, 'Basic 5')
 
    def test_promote_class_requires_confirmation(self):
        self.client.login(username='basic5teacher', password='pass12345')
 
        response = self.client.post(reverse('promote_class'), data={
            'from_class': 'Basic 5',
            'student_pks': [self.student.pk],
            # 'confirm' intentionally omitted
        })
 
        self.assertEqual(response.status_code, 302)
        self.student.refresh_from_db()
        self.assertEqual(self.student.class_name, 'Basic 5')
        self.assertFalse(ClassPromotionRequest.objects.exists())
 
    def test_promote_class_requires_at_least_one_student(self):
        self.client.login(username='basic5teacher', password='pass12345')
 
        response = self.client.post(reverse('promote_class'), data={
            'from_class': 'Basic 5',
            'confirm': 'yes',
            # no student_pks
        })
 
        self.assertEqual(response.status_code, 302)
        self.assertFalse(ClassPromotionRequest.objects.exists())
 
    def test_class_teacher_requests_selected_students_promotion(self):
        self.client.login(username='basic5teacher', password='pass12345')
 
        # Teacher selects only student1 (student2 failed)
        response = self.client.post(reverse('promote_class'), data={
            'from_class': 'Basic 5',
            'confirm': 'yes',
            'student_pks': [self.student.pk],
        })
 
        self.assertEqual(response.status_code, 302)
        # Students not moved yet — request is pending
        self.student.refresh_from_db()
        self.assertEqual(self.student.class_name, 'Basic 5')
        request = ClassPromotionRequest.objects.get()
        self.assertEqual(request.from_class, 'Basic 5')
        self.assertEqual(request.to_class, 'JSS 1')
        self.assertEqual(request.status, ClassPromotionRequest.STATUS_PENDING)
        self.assertEqual(request.student_count, 1)
        self.assertIn(self.student.pk, request.student_pks)
        self.assertNotIn(self.student2.pk, request.student_pks)
 
    def test_class_teacher_cannot_request_another_class_promotion(self):
        self.client.login(username='basic5teacher', password='pass12345')
 
        response = self.client.post(reverse('promote_class'), data={
            'from_class': 'Basic 4',
            'confirm': 'yes',
            'student_pks': [self.student.pk],
        })
 
        self.assertEqual(response.status_code, 302)
        self.assertFalse(ClassPromotionRequest.objects.exists())
 
    def test_admin_approval_moves_only_selected_students(self):
        """Only student1 was selected — student2 must stay in Basic 5."""
        promotion_request = ClassPromotionRequest.objects.create(
            from_class='Basic 5',
            to_class='JSS 1',
            requested_by=self.teacher_user,
            student_count=1,
            student_pks=[self.student.pk],   # only student1
        )
        self.client.login(username='admin', password='pass12345')
 
        response = self.client.post(reverse('approve_class_promotion', args=[promotion_request.pk]))
 
        self.assertEqual(response.status_code, 302)
 
        self.student.refresh_from_db()
        self.student2.refresh_from_db()
        promotion_request.refresh_from_db()
 
        # student1 promoted
        self.assertEqual(self.student.class_name, 'JSS 1')
        # student2 NOT promoted
        self.assertEqual(self.student2.class_name, 'Basic 5')
 
        self.assertEqual(promotion_request.status, ClassPromotionRequest.STATUS_APPROVED)
        self.assertEqual(promotion_request.approved_by, self.staff_user)
 
        # student1 re-enrolled in JSS 1 subjects
        self.assertCountEqual(
            self.student.subjects.values_list('code', flat=True),
            ['ENG J11', 'MAT J11']
        )
        # student2's subjects unchanged
        self.assertIn(self.old_subject, self.student2.subjects.all())
 
    def test_promote_class_rejects_class_without_progression(self):
        self.client.login(username='admin', password='pass12345')
 
        response = self.client.post(reverse('promote_class'), data={
            'from_class': 'SSS 3',
            'confirm': 'yes',
            'student_pks': [self.student.pk],
        })
 
        self.assertEqual(response.status_code, 302)
        self.student.refresh_from_db()
        self.assertEqual(self.student.class_name, 'Basic 5')
        self.assertFalse(ClassPromotionRequest.objects.exists())
 
    def test_duplicate_pending_request_is_rejected(self):
        ClassPromotionRequest.objects.create(
            from_class='Basic 5',
            to_class='JSS 1',
            requested_by=self.teacher_user,
            student_count=1,
            student_pks=[self.student.pk],
        )
        self.client.login(username='basic5teacher', password='pass12345')
 
        self.client.post(reverse('promote_class'), data={
            'from_class': 'Basic 5',
            'confirm': 'yes',
            'student_pks': [self.student.pk],
        })
 
