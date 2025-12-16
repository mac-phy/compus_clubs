from django.db import models
from django.contrib.auth.models import AbstractUser
from django.db import models
from django.utils import timezone


class User(AbstractUser):
    """Custom User model extending Django's AbstractUser"""
    
    ROLE_CHOICES = [
        ('student', 'Student'),
        ('club_admin', 'Club Admin'),
        ('patron', 'Patron'),
    ]
    
    role = models.CharField(max_length=20, choices=ROLE_CHOICES, default='student')
    registration_number = models.CharField(max_length=20, unique=True, null=True, blank=True)
    phone_number = models.CharField(max_length=15, blank=True, null=True)
    course = models.CharField(max_length=100, blank=True, null=True)
    year_of_study = models.IntegerField(null=True, blank=True)
    profile_picture = models.ImageField(upload_to='profiles/', null=True, blank=True)
    
    def __str__(self):
        return f"{self.get_full_name()} ({self.registration_number})"
    
    class Meta:
        db_table = 'users'


class Club(models.Model):
    """Model representing a student club"""
    
    CATEGORY_CHOICES = [
        ('sports', 'Sports'),
        ('academic', 'Academic'),
        ('arts', 'Arts & Culture'),
        ('tech', 'Technology'),
        ('social', 'Social'),
        ('religious', 'Religious'),
    ]
    
    name = models.CharField(max_length=200)
    description = models.TextField()
    category = models.CharField(max_length=20, choices=CATEGORY_CHOICES)
    logo = models.ImageField(upload_to='club_logos/', null=True, blank=True)
    membership_fee = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    founded_date = models.DateField()
    objectives = models.TextField(help_text="Club objectives (one per line)")
    activities = models.TextField(help_text="Regular club activities")
    
    # Leadership
    president_name = models.CharField(max_length=100)
    patron = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, related_name='patroned_clubs')
    
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    
    def __str__(self):
        return self.name
    
    @property
    def member_count(self):
        return self.memberships.filter(payment_status='paid').count()
    
    class Meta:
        db_table = 'clubs'
        ordering = ['name']


class Membership(models.Model):
    """Model representing a student's membership in a club"""
    
    PAYMENT_STATUS_CHOICES = [
        ('pending', 'Pending'),
        ('paid', 'Paid'),
        ('failed', 'Failed'),
    ]
    
    ROLE_CHOICES = [
        ('member', 'Member'),
        ('admin', 'Admin'),
        ('president', 'President'),
        ('secretary', 'Secretary'),
        ('treasurer', 'Treasurer'),
    ]
    
    student = models.ForeignKey(User, on_delete=models.CASCADE, related_name='memberships')
    club = models.ForeignKey(Club, on_delete=models.CASCADE, related_name='memberships')
    role = models.CharField(max_length=20, choices=ROLE_CHOICES, default='member')
    payment_status = models.CharField(max_length=20, choices=PAYMENT_STATUS_CHOICES, default='pending')
    joined_date = models.DateTimeField(auto_now_add=True)
    
    class Meta:
        db_table = 'memberships'
        unique_together = ['student', 'club']
        ordering = ['-joined_date']
    
    def __str__(self):
        return f"{self.student.get_full_name()} - {self.club.name}"


class Event(models.Model):
    """Model representing a club event"""
    
    club = models.ForeignKey(Club, on_delete=models.CASCADE, related_name='events')
    title = models.CharField(max_length=200)
    description = models.TextField()
    date = models.DateTimeField()
    location = models.CharField(max_length=200)
    poster = models.ImageField(upload_to='event_posters/', null=True, blank=True)
    price = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    max_attendees = models.IntegerField(null=True, blank=True)
    
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    
    def __str__(self):
        return f"{self.title} - {self.club.name}"
    
    @property
    def is_free(self):
        return self.price == 0
    
    @property
    def attendee_count(self):
        return self.registrations.filter(payment_status='paid').count()
    
    @property
    def is_upcoming(self):
        return self.date > timezone.now()
    
    class Meta:
        db_table = 'events'
        ordering = ['-date']


class EventRegistration(models.Model):
    """Model representing a student's registration for an event"""
    
    PAYMENT_STATUS_CHOICES = [
        ('pending', 'Pending'),
        ('paid', 'Paid'),
        ('failed', 'Failed'),
    ]
    
    event = models.ForeignKey(Event, on_delete=models.CASCADE, related_name='registrations')
    student = models.ForeignKey(User, on_delete=models.CASCADE, related_name='event_registrations')
    payment_status = models.CharField(max_length=20, choices=PAYMENT_STATUS_CHOICES, default='pending')
    registered_at = models.DateTimeField(auto_now_add=True)
    attended = models.BooleanField(default=False)
    
    class Meta:
        db_table = 'event_registrations'
        unique_together = ['event', 'student']
        ordering = ['-registered_at']
    
    def __str__(self):
        return f"{self.student.get_full_name()} - {self.event.title}"


class Transaction(models.Model):
    """Model for tracking all M-Pesa transactions"""
    
    TRANSACTION_TYPE_CHOICES = [
        ('membership', 'Membership Fee'),
        ('event', 'Event Fee'),
    ]
    
    STATUS_CHOICES = [
        ('pending', 'Pending'),
        ('completed', 'Completed'),
        ('failed', 'Failed'),
    ]
    
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='transactions')
    transaction_type = models.CharField(max_length=20, choices=TRANSACTION_TYPE_CHOICES)
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    phone_number = models.CharField(max_length=15)
    
    # M-Pesa specific fields
    merchant_request_id = models.CharField(max_length=100, unique=True)
    checkout_request_id = models.CharField(max_length=100, unique=True)
    mpesa_receipt_number = models.CharField(max_length=100, blank=True, null=True)
    
    # Related objects (one will be filled based on transaction_type)
    membership = models.ForeignKey(Membership, on_delete=models.SET_NULL, null=True, blank=True)
    event_registration = models.ForeignKey(EventRegistration, on_delete=models.SET_NULL, null=True, blank=True)
    
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='pending')
    created_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    
    class Meta:
        db_table = 'transactions'
        ordering = ['-created_at']
    
    def __str__(self):
        return f"{self.transaction_type} - {self.amount} - {self.status}"


class Announcement(models.Model):
    """Model for club announcements"""
    
    club = models.ForeignKey(Club, on_delete=models.CASCADE, related_name='announcements')
    title = models.CharField(max_length=200)
    content = models.TextField()
    posted_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    
    class Meta:
        db_table = 'announcements'
        ordering = ['-created_at']
    
    def __str__(self):
        return f"{self.club.name} - {self.title}"