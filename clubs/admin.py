from django.contrib import admin
from .models import User, Club, Membership, Event, EventRegistration, Transaction, Announcement


@admin.register(User)
class UserAdmin(admin.ModelAdmin):
    list_display = ('username', 'registration_number', 'role', 'phone_number', 'course', 'year_of_study')
    list_filter = ('role', 'course', 'year_of_study')
    search_fields = ('username', 'registration_number', 'phone_number')

@admin.register(Club)
class ClubAdmin(admin.ModelAdmin):
    list_display = ('name', 'category', 'membership_fee', 'founded_date', 'president_name', 'member_count')
    list_filter = ('category',)
    search_fields = ('name', 'description')

@admin.register(Membership)
class MembershipAdmin(admin.ModelAdmin):
    list_display = ('student', 'club', 'role', 'payment_status', 'joined_date')
    list_filter = ('role', 'payment_status')
    search_fields = ('student__username', 'club__name')

@admin.register(Event)
class EventAdmin(admin.ModelAdmin):
    list_display = ('title', 'club', 'date', 'location', 'price', 'attendee_count')
    list_filter = ('club', 'date')
    search_fields = ('title', 'description')

@admin.register(EventRegistration)
class EventRegistrationAdmin(admin.ModelAdmin):
    list_display = ('event', 'student', 'payment_status', 'registered_at', 'attended')
    list_filter = ('payment_status', 'attended')
    search_fields = ('event__title', 'student__username')

@admin.register(Transaction)
class TransactionAdmin(admin.ModelAdmin):
    list_display = ('transaction_type', 'user', 'amount', 'status', 'created_at')
    list_filter = ('status', 'transaction_type')
    search_fields = ('mpesa_receipt_number', 'user__username')

@admin.register(Announcement)
class AnnouncementAdmin(admin.ModelAdmin):
    list_display = ('club', 'title', 'posted_by', 'created_at')
    search_fields = ('title', 'club__name', 'posted_by__username')
