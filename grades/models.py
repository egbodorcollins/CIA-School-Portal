import re

from django.core.exceptions import ValidationError
from django.db import IntegrityError, models, transaction
from django.core.validators import MinValueValidator, MaxValueValidator
from datetime import datetime
from django.contrib.auth.models import User
from django.db.models.signals import post_save
from django.dispatch import receiver

TERM_CHOICES = [
    ('first_term', 'First Term'),
    ('second_term', 'Second Term'),
    ('third_term', 'Third Term'),
    ('session', 'Session Average'),
]

TERM_MAP = {
    '1': 'First Term',
    '2': 'Second Term',
    '3': 'Third Term',
}


ACADEMIC_YEAR_RE = re.compile(r'^\d{4}/\d{4}$')


def default_academic_year():
    year = datetime.today().year
    # Academic sessions are stored by the year they start, e.g. 2025/2026.
    start_year = year if datetime.today().month >= 9 else year - 1
    return f'{start_year}/{start_year + 1}'


def validate_academic_year(value):
    if not ACADEMIC_YEAR_RE.match(value or ''):
        raise ValidationError('Use the format YYYY/YYYY, for example 2025/2026.')

    start, end = [int(part) for part in value.split('/')]
    if end != start + 1:
        raise ValidationError('Academic year must cover two consecutive years, for example 2025/2026.')


class Student(models.Model):
    """Model for storing student information"""
    STATUS_ACTIVE = 'active'
    STATUS_LEFT = 'left'
    STATUS_EXPELLED = 'expelled'
    STATUS_CHOICES = [
        (STATUS_ACTIVE, 'Active'),
        (STATUS_LEFT, 'Left school'),
        (STATUS_EXPELLED, 'Expelled'),
    ]
    student_id = models.CharField(max_length=20, unique=True, db_index=True, help_text="Unique student ID")
    first_name = models.CharField(max_length=100)
    other_names = models.CharField(max_length=100, blank=True, null=True)
    last_name = models.CharField(max_length=100)
    class_name = models.CharField(max_length=50, blank=True, null=True, help_text="Student's class (e.g., JSS1A, SS2B)")
    nationality = models.CharField(max_length=50, default='Nigeria')
    state_of_origin = models.CharField(max_length=50, blank=True, null=True)
    club_and_society = models.CharField(max_length=100, blank=True, null=True)
    date_of_birth = models.DateField(blank=True, null=True)
    enrollment_date = models.DateField(default=datetime.today)
    status = models.CharField(max_length=12, choices=STATUS_CHOICES, default=STATUS_ACTIVE, db_index=True)
    subjects = models.ManyToManyField('Subject', blank=True, related_name='students', help_text='Subjects the student is enrolled in for the current term')
    
    class Meta:
        ordering = ['last_name', 'first_name']
        verbose_name = "Student"
        verbose_name_plural = "Students"
        indexes = [
            models.Index(fields=['last_name', 'first_name']),
            models.Index(fields=['class_name']),
        ]
    
    def __str__(self):
        return f"{self.full_name} ({self.student_id})"

    @property
    def full_name(self):
        return ' '.join(part for part in [self.last_name, self.first_name, self.other_names] if part)


class Subject(models.Model):
    """Model for storing subject/course information"""
    code = models.CharField(max_length=20, unique=True, db_index=True)
    name = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    credit_hours = models.IntegerField(default=3)
    
    class Meta:
        ordering = ['code']
        verbose_name = "Subject"
        verbose_name_plural = "Subjects"
    
    def __str__(self):
        return f"{self.code} - {self.name}"


class TermSetting(models.Model):
    current_academic_year = models.CharField(
        max_length=9,
        default=default_academic_year,
        validators=[validate_academic_year],
        help_text='Set the active academic year, e.g. 2025/2026'
    )
    current_term = models.CharField(
        max_length=20,
        choices=TERM_CHOICES,
        default='first_term',
        help_text='Set the currently active academic term for the portal'
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Term Setting'
        verbose_name_plural = 'Term Settings'

    def save(self, *args, **kwargs):
        TermSetting.objects.exclude(pk=self.pk).delete()
        super().save(*args, **kwargs)

    @classmethod
    def get_current_term(cls):
        term_setting = cls.objects.order_by('-updated_at').first()
        return term_setting.current_term if term_setting else 'first_term'

    @classmethod
    def get_current_academic_year(cls):
        term_setting = cls.objects.order_by('-updated_at').first()
        return term_setting.current_academic_year if term_setting else default_academic_year()

    @classmethod
    def get_current_period(cls):
        term_setting = cls.objects.order_by('-updated_at').first()
        if term_setting:
            return term_setting.current_academic_year, term_setting.current_term
        return default_academic_year(), 'first_term'

    def __str__(self):
        return f'{self.current_academic_year} - {self.get_current_term_display()}'


class ResultPublication(models.Model):
    """Controls when a student's results become visible in the portal."""
    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name='result_publications')
    academic_year = models.CharField(
        max_length=9,
        default=default_academic_year,
        validators=[validate_academic_year],
        help_text='Academic year for this result publication'
    )
    term = models.CharField(
        max_length=20,
        choices=TERM_CHOICES,
        default='first_term',
        help_text='Academic term for this result publication'
    )
    is_fee_cleared = models.BooleanField(
        default=False,
        help_text='Allow the student to view or print results after school fees are cleared.'
    )
    is_results_approved = models.BooleanField(
        default=False,
        help_text='Require school approval before releasing results to the student portal.'
    )
    approved_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='approved_result_publications')
    approved_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Result Publication'
        verbose_name_plural = 'Result Publications'
        unique_together = ['student', 'academic_year', 'term']

    def __str__(self):
        return f'{self.student} - {self.academic_year} {self.term}'

    @property
    def is_available(self):
        return self.is_fee_cleared and self.is_results_approved


class Announcement(models.Model):
    AUDIENCE_EVERYONE = 'everyone'
    AUDIENCE_STAFF = 'staff'
    AUDIENCE_CLASS_TEACHERS = 'class_teachers'
    AUDIENCE_SUBJECT_TEACHERS = 'subject_teachers'
    AUDIENCE_STUDENTS = 'students'
    AUDIENCE_CLASSES = 'classes'
    AUDIENCE_INDIVIDUALS = 'individuals'

    AUDIENCE_CHOICES = [
        (AUDIENCE_EVERYONE, 'Everyone'),
        (AUDIENCE_STAFF, 'All Staff'),
        (AUDIENCE_CLASS_TEACHERS, 'Class Teachers'),
        (AUDIENCE_SUBJECT_TEACHERS, 'Subject Teachers'),
        (AUDIENCE_STUDENTS, 'Students'),
        (AUDIENCE_CLASSES, 'Specific Classes'),
        (AUDIENCE_INDIVIDUALS, 'Specific Individuals'),
    ]

    title = models.CharField(max_length=200)
    body = models.TextField()
    audience = models.CharField(max_length=30, choices=AUDIENCE_CHOICES, default=AUDIENCE_EVERYONE)
    target_classes = models.JSONField(default=list, blank=True)
    target_users = models.ManyToManyField(User, blank=True, related_name='targeted_announcements')
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='created_announcements')
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['audience', 'is_active']),
            models.Index(fields=['created_at']),
        ]

    def __str__(self):
        return self.title


class Grade(models.Model):
    """Model for storing student grades for each subject"""
    TERM_CHOICES = TERM_CHOICES
    GRADE_CHOICES = [
        ('A', 'A (90-100)'),
        ('B', 'B (80-89)'),
        ('C', 'C (70-79)'),
        ('D', 'D (60-69)'),
        ('E', 'E (50-59)'),
        ('F', 'F (Below 50)'),
    ]
    
    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name='grades')
    subject = models.ForeignKey(Subject, on_delete=models.CASCADE, related_name='grades')

    # Component breakdown (weights: HW=5, C.W.=10, PROJ=5, 1st TEST=10, MID=10, EXAM=60)
    homework = models.FloatField(
        validators=[MinValueValidator(0), MaxValueValidator(5)],
        default=0,
        help_text="Home work (max 5)"
    )
    class_work = models.FloatField(
        validators=[MinValueValidator(0), MaxValueValidator(10)],
        default=0,
        help_text="Class work (max 10)"
    )
    project = models.FloatField(
        validators=[MinValueValidator(0), MaxValueValidator(5)],
        default=0,
        help_text="Project (max 5)"
    )
    first_test = models.FloatField(
        validators=[MinValueValidator(0), MaxValueValidator(10)],
        default=0,
        help_text="1st test (max 10)"
    )
    midterm_test = models.FloatField(
        validators=[MinValueValidator(0), MaxValueValidator(10)],
        default=0,
        help_text="Mid-term test (max 10)"
    )
    exam = models.FloatField(
        validators=[MinValueValidator(0), MaxValueValidator(60)],
        default=0,
        help_text="Exams (max 60)"
    )

    # Total marks (computed from components)
    marks = models.FloatField(
        validators=[MinValueValidator(0), MaxValueValidator(100)],
        default=0,
        help_text="Total marks out of 100",
        editable=False,
    )
    letter_grade = models.CharField(max_length=2, choices=GRADE_CHOICES)
    academic_year = models.CharField(
        max_length=9,
        default=default_academic_year,
        validators=[validate_academic_year],
        help_text='Academic year for this grade, e.g. 2025/2026'
    )
    term = models.CharField(
        max_length=20,
        choices=TERM_CHOICES,
        default='first_term',
        help_text="Academic term for the grade"
    )
    date_recorded = models.DateTimeField(auto_now_add=True)
    last_updated = models.DateTimeField(auto_now=True)
    remarks = models.TextField(blank=True, null=True)
    
    class Meta:
        ordering = ['-academic_year', '-term', 'student', 'subject']
        verbose_name = "Grade"
        verbose_name_plural = "Grades"
        # Ensure one grade per student per subject per academic period.
        unique_together = ['student', 'subject', 'academic_year', 'term']
        indexes = [
            models.Index(fields=['student', 'academic_year', 'term']),
            models.Index(fields=['subject', 'academic_year', 'term']),
            models.Index(fields=['letter_grade']),
        ]
    
    def __str__(self):
        return f"{self.student} - {self.subject} ({self.academic_year} {self.term}): {self.letter_grade}"
    
    def save(self, *args, **kwargs):
        """Compute total from components, then assign letter grade."""
        total = (
            (self.homework or 0) +
            (self.class_work or 0) +
            (self.project or 0) +
            (self.first_test or 0) +
            (self.midterm_test or 0) +
            (self.exam or 0)
        )
        # Clamp to [0, 100]
        total = max(0, min(100, total))
        self.marks = total

        if self.marks >= 90:
            self.letter_grade = 'A'
        elif self.marks >= 80:
            self.letter_grade = 'B'
        elif self.marks >= 70:
            self.letter_grade = 'C'
        elif self.marks >= 60:
            self.letter_grade = 'D'
        elif self.marks >= 50:
            self.letter_grade = 'E'
        else:
            self.letter_grade = 'F'

        if kwargs.get('update_fields') is not None:
            kwargs['update_fields'] = set(kwargs['update_fields']) | {'marks', 'letter_grade'}

        super().save(*args, **kwargs)


class BehavioralGrade(models.Model):
    """Model for storing student behavioral/character grades"""
    BEHAVIORAL_GRADES = [
        ('A', 'A - Excellent'),
        ('B', 'B - Very Good'),
        ('C', 'C - Good'),
        ('D', 'D - Satisfactory'),
        ('E', 'E - Needs Improvement'),
        ('F', 'F - Poor'),
    ]
    
    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name='behavioral_grades')
    academic_year = models.CharField(
        max_length=9,
        default=default_academic_year,
        validators=[validate_academic_year],
        help_text='Academic year for this behavioral assessment, e.g. 2025/2026'
    )
    term = models.CharField(
        max_length=20,
        choices=TERM_CHOICES,
        default='first_term',
        help_text="Academic term for the behavioral assessment"
    )
    
    # Behavioral traits graded A-F
    punctuality = models.CharField(max_length=1, choices=BEHAVIORAL_GRADES, default='C')
    relationship_with_staff = models.CharField(verbose_name='Relationship with Staff', max_length=1, choices=BEHAVIORAL_GRADES, default='C')
    politeness = models.CharField(max_length=1, choices=BEHAVIORAL_GRADES, default='C')
    neatness = models.CharField(max_length=1, choices=BEHAVIORAL_GRADES, default='C')
    co_operation = models.CharField(max_length=1, choices=BEHAVIORAL_GRADES, default='C')
    obedience = models.CharField(max_length=1, choices=BEHAVIORAL_GRADES, default='C')
    attentiveness = models.CharField(max_length=1, choices=BEHAVIORAL_GRADES, default='C')
    adjustment_in_school = models.CharField(max_length=1, choices=BEHAVIORAL_GRADES, default='C')
    relationship_with_peers = models.CharField(max_length=1, choices=BEHAVIORAL_GRADES, default='C')
    
    # Number of times present (numeric field)
    times_present = models.PositiveIntegerField(verbose_name='Times Present', default=0, help_text="Number of times present during the term")
    
    date_recorded = models.DateTimeField(auto_now_add=True)
    last_updated = models.DateTimeField(auto_now=True)
    remarks = models.TextField(blank=True, null=True)
    
    class Meta:
        ordering = ['-academic_year', '-term', 'student']
        verbose_name = "Behavioral Grade"
        verbose_name_plural = "Behavioral Grades"
        # Ensure one behavioral assessment per student per academic period.
        unique_together = ['student', 'academic_year', 'term']
        indexes = [
            models.Index(fields=['student', 'academic_year', 'term']),
        ]
    
    def __str__(self):
        return f"{self.student} - Behavioral Assessment ({self.academic_year} {self.term})"


class Profile(models.Model):
    ROLE_ADMIN = 'admin'
    ROLE_CLASS_TEACHER = 'class_teacher'
    ROLE_SUBJECT_TEACHER = 'subject_teacher'
    ROLE_STUDENT = 'student'

    ROLE_CHOICES = [
        (ROLE_ADMIN, 'Admin'),
        (ROLE_CLASS_TEACHER, 'Class Teacher'),
        (ROLE_SUBJECT_TEACHER, 'Subject Teacher'),
        (ROLE_STUDENT, 'Student'),
    ]

    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='profile')
    role = models.CharField(max_length=20, choices=ROLE_CHOICES, default=ROLE_STUDENT)
    assigned_class = models.CharField(max_length=50, blank=True, null=True, help_text="Class assigned to class teacher (e.g., Basic 1)")
    assigned_subjects = models.ManyToManyField(Subject, blank=True, related_name='assigned_teachers')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'User Profile'
        verbose_name_plural = 'User Profiles'

    def __str__(self):
        return f'{self.user.username} ({self.get_role_display()})'


class ClassPromotionRequest(models.Model):
    STATUS_PENDING = 'pending'
    STATUS_APPROVED = 'approved'
    STATUS_REJECTED = 'rejected'

    STATUS_CHOICES = [
        (STATUS_PENDING, 'Pending'),
        (STATUS_APPROVED, 'Approved'),
        (STATUS_REJECTED, 'Rejected'),
    ]

    from_class = models.CharField(max_length=50)
    to_class = models.CharField(max_length=50)
    requested_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='promotion_requests')
    approved_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='approved_promotion_requests')
    student_count = models.PositiveIntegerField(default=0)
    student_pks = models.JSONField(
        default=list,
        blank=True,
        help_text='Primary keys of individual students selected for promotion',
    )
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_PENDING)
    created_at = models.DateTimeField(auto_now_add=True)
    reviewed_at = models.DateTimeField(blank=True, null=True)

    class Meta:
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['status', 'from_class']),
        ]

    def __str__(self):
        return f'{self.from_class} to {self.to_class} ({self.get_status_display()})'


class Activity(models.Model):
    ACTION_GRADE_CREATED = 'grade_created'
    ACTION_GRADE_UPDATED = 'grade_updated'
    ACTION_BEHAVIORAL_CREATED = 'behavioral_created'
    ACTION_BEHAVIORAL_UPDATED = 'behavioral_updated'
    ACTION_STUDENT_REGISTERED = 'student_registered'
    ACTION_TEACHER_REGISTERED = 'teacher_registered'

    ACTION_CHOICES = [
        (ACTION_GRADE_CREATED, 'Grade created'),
        (ACTION_GRADE_UPDATED, 'Grade updated'),
        (ACTION_BEHAVIORAL_CREATED, 'Behavioral created'),
        (ACTION_BEHAVIORAL_UPDATED, 'Behavioral updated'),
        (ACTION_STUDENT_REGISTERED, 'Student registered'),
        (ACTION_TEACHER_REGISTERED, 'Teacher registered'),
    ]

    actor = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='activities')
    action_type = models.CharField(max_length=50, choices=ACTION_CHOICES)
    target_student = models.ForeignKey(Student, on_delete=models.SET_NULL, null=True, blank=True, related_name='activities')
    target_subject = models.ForeignKey(Subject, on_delete=models.SET_NULL, null=True, blank=True, related_name='activities')
    description = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        actor = self.actor.get_full_name() or (self.actor.username if self.actor else 'System')
        return f"{actor} - {self.get_action_type_display()} ({self.created_at:%Y-%m-%d %H:%M})"


class PasswordResetRequest(models.Model):
    STATUS_PENDING = 'pending'
    STATUS_APPROVED = 'approved'
    STATUS_REJECTED = 'rejected'

    STATUS_CHOICES = [
        (STATUS_PENDING, 'Pending'),
        (STATUS_APPROVED, 'Approved'),
        (STATUS_REJECTED, 'Rejected'),
    ]

    username = models.CharField(max_length=150, help_text='Username for the account to reset')
    user = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='password_reset_requests')
    requested_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='initiated_password_reset_requests')
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_PENDING)
    note = models.TextField(blank=True, null=True)
    approved_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='approved_password_reset_requests')
    created_at = models.DateTimeField(auto_now_add=True)
    reviewed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f'Password reset for {self.username} ({self.get_status_display()})'


@receiver(post_save, sender=User)
def create_or_update_user_profile(sender, instance, created, **kwargs):
    # Ignore raw imports (like loading data from a backup/fixture)
    if kwargs.get('raw', False):
        return

    if created:
        # 'atomic' ensures this block is treated as a single unit
        with transaction.atomic():
            try:
                # get_or_create is the "first line of defense"
                Profile.objects.get_or_create(user=instance)
            except IntegrityError:
                # If a race condition happened and it exists, just exit quietly
                pass
