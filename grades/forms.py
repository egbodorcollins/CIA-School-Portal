import re

from django import forms
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.db.models import Q
from django.utils import timezone
from .models import Student, Subject, Grade, BehavioralGrade, TermSetting, Profile, Announcement
from .subject_map import STANDARD_SUBJECTS


AUTO_STUDENT_PASSWORD = 'CIA@123456'


CLASS_CODE_MAP = {
    'PRESCHOOL': 'PS',
    'PRE SCHOOL': 'PS',
    'NURSERY1': 'N1',
    'NURSERY2': 'N2',
    'PS': 'PS',
    'N1': 'N1',
    'N2': 'N2',
    'BASIC1': 'B1',
    'BASIC2': 'B2',
    'BASIC3': 'B3',
    'BASIC4': 'B4',
    'BASIC5': 'B5',
    'B1': 'B1',
    'B2': 'B2',
    'B3': 'B3',
    'B4': 'B4',
    'B5': 'B5',
    'JSS1': 'J1',
    'JSS2': 'J2',
    'JSS3': 'J3',
    'J1': 'J1',
    'J2': 'J2',
    'J3': 'J3',
    'SSS1': 'S1',
    'SSS2': 'S2',
    'SSS3': 'S3',
    'S1': 'S1',
    'S2': 'S2',
    'S3': 'S3',
}

CLASS_CHOICES = [
    ('Pre-School', 'Pre-School'),
    ('Nursery 1', 'Nursery 1'),
    ('Nursery 2', 'Nursery 2'),
    ('Basic 1', 'Basic 1'),
    ('Basic 2', 'Basic 2'),
    ('Basic 3', 'Basic 3'),
    ('Basic 4', 'Basic 4'),
    ('Basic 5', 'Basic 5'),
    ('JSS 1', 'JSS 1'),
    ('JSS 2', 'JSS 2'),
    ('JSS 3', 'JSS 3'),
    ('SSS 1', 'SSS 1'),
    ('SSS 2', 'SSS 2'),
    ('SSS 3', 'SSS 3'),
]


def normalize_class_name(class_name):
    return ''.join(character for character in str(class_name).upper() if character.isalnum())


def get_class_code(class_name):
    return CLASS_CODE_MAP.get(normalize_class_name(class_name))


def normalize_name(value):
    if value is None:
        return ''

    normalized_parts = []
    for part in str(value).strip().split():
        if "'" in part:
            segments = part.split("'")
            part = "'".join(segment[:1].upper() + segment[1:].lower() for segment in segments)
        elif "-" in part:
            segments = part.split("-")
            part = "-".join(segment[:1].upper() + segment[1:].lower() for segment in segments)
        else:
            part = part[:1].upper() + part[1:].lower()
        normalized_parts.append(part)

    return ' '.join(normalized_parts)


def generate_student_id(class_name):
    class_code = get_class_code(class_name)
    if not class_code:
        raise ValidationError('Please select a valid class name before creating the student account.')

    registration_year = timezone.now().year
    prefix = f'CIA/{class_code}{registration_year}/'
    latest_sequence = 0

    # Check existing Student records
    for student_id in Student.objects.filter(student_id__startswith=prefix).values_list('student_id', flat=True):
        suffix = student_id.rsplit('/', 1)[-1]
        try:
            latest_sequence = max(latest_sequence, int(suffix, 16))
        except ValueError:
            continue

    # Also check User model to catch orphaned accounts where
    # the Student record was deleted but the User account remains
    for username in User.objects.filter(username__startswith=prefix).values_list('username', flat=True):
        suffix = username.rsplit('/', 1)[-1]
        try:
            latest_sequence = max(latest_sequence, int(suffix, 16))
        except ValueError:
            continue

    return f'{prefix}{latest_sequence + 1:04X}'


def enroll_student_in_standard_subjects(student, class_name=None, term=None, clear_existing=False):
    class_code = get_class_code(class_name or student.class_name)
    current_term = term or TermSetting.get_current_term()
    term_digit = {'first_term': '1', 'second_term': '2', 'third_term': '3'}.get(current_term, '1')

    if clear_existing:
        student.subjects.clear()

    if not class_code:
        return 0

    abbrs = [abbr for abbr, _ in STANDARD_SUBJECTS.get(class_code, [])]
    codes = [f"{abbr} {class_code}{term_digit}" for abbr in abbrs]
    custom_subjects = Subject.objects.none()
    for digit in '123':
        custom_subjects = custom_subjects | Subject.objects.filter(code__endswith=f'{class_code}{digit}')
    subjects_qs = (Subject.objects.filter(code__in=codes) | custom_subjects).distinct()

    if clear_existing:
        student.subjects.add(*subjects_qs)
    else:
        student.subjects.set(subjects_qs)

    return subjects_qs.count()


class ClassSubjectForm(forms.Form):
    class_name = forms.ChoiceField(choices=CLASS_CHOICES, label='Class')
    name = forms.CharField(max_length=200, label='Subject name')
    abbreviation = forms.CharField(
        max_length=8,
        label='Subject code',
        help_text='Use letters only, for example LIT or GOV. All three term versions will be created.',
    )

    def clean_abbreviation(self):
        abbreviation = self.cleaned_data['abbreviation'].strip().upper()
        if not re.fullmatch(r'[A-Z]{2,8}', abbreviation):
            raise forms.ValidationError('Use 2 to 8 letters for the subject code.')
        return abbreviation

    def clean_name(self):
        name = self.cleaned_data['name'].strip()
        if not name:
            raise forms.ValidationError('Enter a subject name.')
        return name

    def clean(self):
        cleaned_data = super().clean()
        class_code = get_class_code(cleaned_data.get('class_name'))
        name = cleaned_data.get('name') or ''
        abbreviation = cleaned_data.get('abbreviation')
        if not class_code or not name or not abbreviation:
            return cleaned_data

        for digit in '123':
            existing = Subject.objects.filter(code=f'{abbreviation} {class_code}{digit}').first()
            if existing and existing.name.strip().casefold() != name.casefold():
                self.add_error('name', f"Code {existing.code} is already used by {existing.name}.")
                break
        return cleaned_data


class StudentSignUpForm(forms.Form):
    first_name = forms.CharField(max_length=150, required=True)
    other_names = forms.CharField(max_length=100, required=False, label='Other names')
    last_name = forms.CharField(max_length=150, required=True)
    class_name = forms.ChoiceField(choices=CLASS_CHOICES, required=True, help_text="Select the student's class so the portal can generate the student ID.")
    nationality = forms.CharField(max_length=50, required=False, initial='Nigeria')
    state_of_origin = forms.CharField(max_length=50, required=False)
    club_and_society = forms.CharField(max_length=100, required=False)
    date_of_birth = forms.DateField(required=False, widget=forms.DateInput(attrs={'type': 'date'}))

    def __init__(self, *args, **kwargs):
        self.user = kwargs.pop('user', None)
        super().__init__(*args, **kwargs)
        # If a Class Teacher is logged in, hide the class field and pre-fill it
        if self.user and hasattr(self.user, 'profile'):
            profile = self.user.profile
            if profile.role == Profile.ROLE_CLASS_TEACHER:
                self.fields['class_name'].widget = forms.HiddenInput()
                self.fields['class_name'].initial = profile.assigned_class
                self.fields['class_name'].required = False

    def clean_class_name(self):
        if self.user and hasattr(self.user, 'profile') and self.user.profile.role == Profile.ROLE_CLASS_TEACHER:
            return self.user.profile.assigned_class

        class_name = self.cleaned_data.get('class_name', '').strip()
        if not get_class_code(class_name):
            raise ValidationError('Please choose a supported class name.')
        return class_name

    def clean_first_name(self):
        return normalize_name(self.cleaned_data.get('first_name', ''))

    def clean_other_names(self):
        return normalize_name(self.cleaned_data.get('other_names', ''))

    def clean_last_name(self):
        return normalize_name(self.cleaned_data.get('last_name', ''))

    def clean(self):
        cleaned_data = super().clean()
        first_name = cleaned_data.get('first_name', '')
        other_names = cleaned_data.get('other_names', '')
        last_name = cleaned_data.get('last_name', '')
        class_name = cleaned_data.get('class_name', '')

        if first_name and last_name and class_name:
            duplicate_query = Student.objects.filter(class_name=class_name, first_name__iexact=first_name, last_name__iexact=last_name)
            if other_names:
                duplicate_query = duplicate_query.filter(other_names__iexact=other_names)
            else:
                duplicate_query = duplicate_query.filter(Q(other_names__isnull=True) | Q(other_names=''))

            if duplicate_query.exists():
                raise ValidationError('A student with this name already exists in the selected class. Please review the existing record before registering again.')

        return cleaned_data

    def clean_date_of_birth(self):
        date_of_birth = self.cleaned_data.get('date_of_birth')
        if date_of_birth and date_of_birth > timezone.now().date():
            raise ValidationError("Date of birth cannot be in the future.")
        return date_of_birth

    def save(self, commit=True):
        generated_username = generate_student_id(self.cleaned_data['class_name'])
        user = User(username=generated_username)
        user.first_name = self.cleaned_data['first_name']
        user.last_name = self.cleaned_data['last_name']
        user.set_password(AUTO_STUDENT_PASSWORD)

        student = Student(
            student_id=generated_username,
            first_name=self.cleaned_data['first_name'],
            other_names=self.cleaned_data.get('other_names') or '',
            last_name=self.cleaned_data['last_name'],
            class_name=self.cleaned_data['class_name'],
            nationality=self.cleaned_data.get('nationality') or 'Nigeria',
            state_of_origin=self.cleaned_data.get('state_of_origin') or '',
            club_and_society=self.cleaned_data.get('club_and_society') or '',
            date_of_birth=self.cleaned_data.get('date_of_birth'),
        )

        if commit:
            user.save()
            student.save()
            
            # The signal creates the profile, we just need to update it
            profile, _ = Profile.objects.get_or_create(user=user)
            profile = user.profile
            profile.role = Profile.ROLE_STUDENT
            profile.save()

            # Auto-enroll the student into standard subjects for their class for the active term
            try:
                enroll_student_in_standard_subjects(student, self.cleaned_data['class_name'])
            except Exception:
                # non-fatal: if auto-enroll fails, continue without blocking registration
                pass

        return user


class GradeEntryForm(forms.ModelForm):
    COMPONENT_FIELDS = ['homework', 'class_work', 'project', 'first_test', 'midterm_test', 'exam']

    class Meta:
        model = Grade
        fields = [
            'student', 'subject',
            'homework', 'class_work', 'project', 'first_test', 'midterm_test', 'exam',
            'remarks'
        ]
        widgets = {
            'remarks': forms.Textarea(attrs={'rows': 3}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field_name in self.COMPONENT_FIELDS:
            self.fields[field_name].required = False

    def clean(self):
        cleaned = super().clean()

        for field_name in self.COMPONENT_FIELDS:
            if cleaned.get(field_name) is None:
                existing_value = getattr(self.instance, field_name, None) if self.instance and self.instance.pk else None
                cleaned[field_name] = existing_value if existing_value is not None else 0

        total = sum(cleaned.get(field_name) or 0 for field_name in self.COMPONENT_FIELDS)
        if total < 0 or total > 100:
            raise ValidationError('Total of components must be between 0 and 100.')

        return cleaned


class BehavioralGradeEntryForm(forms.ModelForm):
    class Meta:
        model = BehavioralGrade
        fields = [
            'student', 'punctuality', 'relationship_with_staff', 'politeness',
            'neatness', 'co_operation', 'obedience', 'attentiveness',
            'adjustment_in_school', 'relationship_with_peers', 'times_present', 'remarks'
        ]
        labels = {
            'remarks': 'Class Teacher Comment',
        }
        widgets = {
            'remarks': forms.Textarea(attrs={
                'rows': 3,
                'placeholder': 'Enter the class teacher comment for this student.',
            }),
        }

    def clean_times_present(self):
        times_present = self.cleaned_data.get('times_present')
        if times_present is None or times_present < 0:
            raise ValidationError('Times present cannot be negative.')
        return times_present


class TermSettingForm(forms.ModelForm):
    class Meta:
        model = TermSetting
        fields = ['current_academic_year', 'current_term']


class AnnouncementForm(forms.ModelForm):
    target_classes = forms.MultipleChoiceField(
        choices=CLASS_CHOICES,
        required=False,
        widget=forms.SelectMultiple,
        help_text='Use for announcements that should reach specific classes.',
    )
    target_users = forms.ModelMultipleChoiceField(
        queryset=User.objects.select_related('profile').order_by('username'),
        required=False,
        widget=forms.SelectMultiple,
        help_text='Use for announcements that should reach named portal users.',
    )

    class Meta:
        model = Announcement
        fields = ['title', 'body', 'audience', 'target_classes', 'target_users', 'is_active']
        widgets = {
            'body': forms.Textarea(attrs={'rows': 5}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance and self.instance.pk:
            self.fields['target_classes'].initial = self.instance.target_classes or []

    def clean(self):
        cleaned_data = super().clean()
        audience = cleaned_data.get('audience')
        target_classes = cleaned_data.get('target_classes') or []
        target_users = cleaned_data.get('target_users')

        if audience == Announcement.AUDIENCE_CLASSES and not target_classes:
            self.add_error('target_classes', 'Choose at least one class for a class announcement.')
        if audience == Announcement.AUDIENCE_INDIVIDUALS and not target_users:
            self.add_error('target_users', 'Choose at least one person for an individual announcement.')
        return cleaned_data

    def save(self, commit=True):
        announcement = super().save(commit=False)
        announcement.target_classes = list(self.cleaned_data.get('target_classes') or [])
        if commit:
            announcement.save()
            self.save_m2m()
        return announcement


class TeacherCreationForm(forms.Form):
    username = forms.CharField(max_length=150, required=True, help_text="Login username for the teacher")
    first_name = forms.CharField(max_length=150, required=False)
    last_name = forms.CharField(max_length=150, required=False)
    email = forms.EmailField(required=False)
    role = forms.ChoiceField(choices=Profile.ROLE_CHOICES, required=True)
    assigned_class = forms.ChoiceField(choices=[('', '---------')] + CLASS_CHOICES, required=False)
    assigned_subjects = forms.ModelMultipleChoiceField(queryset=Subject.objects.all(), required=False, widget=forms.SelectMultiple)
    password = forms.CharField(required=False, widget=forms.PasswordInput, help_text='Optional initial password; defaults to the portal default if left blank')

    def clean_username(self):
        username = self.cleaned_data.get('username')
        if username and User.objects.filter(username=username).exists():
            raise ValidationError('A user with this username already exists.')
        return username

    def save(self, commit=True):
        username = self.cleaned_data.get('username')
        user = User(username=username)
        user.first_name = self.cleaned_data.get('first_name', '')
        user.last_name = self.cleaned_data.get('last_name', '')
        user.email = self.cleaned_data.get('email', '')
        password = self.cleaned_data.get('password') or AUTO_STUDENT_PASSWORD
        user.set_password(password)
        if commit:
            user.save()
            # Update the profile created by the signal
            profile, _ = Profile.objects.get_or_create(user=user)
            profile = user.profile
            profile.role = self.cleaned_data.get('role')
            profile.assigned_class = self.cleaned_data.get('assigned_class') or ''
            profile.save()
            
            subjects = self.cleaned_data.get('assigned_subjects')
            if subjects:
                profile.assigned_subjects.set(subjects)
        return user


class PasswordResetRequestForm(forms.Form):
    username = forms.CharField(max_length=150, required=True, help_text='Enter the username of the account')
    note = forms.CharField(required=False, widget=forms.Textarea(attrs={'rows':3}), help_text='Optional note or reason for the request')

    def clean_username(self):
        username = self.cleaned_data.get('username')
        if not User.objects.filter(username__iexact=username).exists():
            raise ValidationError('No account found with that username.')
        return User.objects.get(username__iexact=username).username
