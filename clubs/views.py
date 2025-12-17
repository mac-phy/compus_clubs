# clubs/views.py

from django.urls import reverse
from django.utils import timezone
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required
from django.contrib import messages


from django.http import JsonResponse, HttpResponse
from django.views.decorators.csrf import csrf_exempt
from django.contrib.sites.shortcuts import get_current_site
TEST_MODE = True  
from django.db.models import Count, Sum, Q
from django.utils.timezone import now


from functools import wraps

import json

from .models import (
    Announcement, User, Club, Membership, Event,
    EventRegistration, Transaction
)

from .mpesa import MpesaAPI

import csv



def export_members(request):
    response = HttpResponse(content_type='text/csv')
    response['Content-Disposition'] = 'attachment; filename="all_members.csv"'

    writer = csv.writer(response)
    writer.writerow(['Full Name', 'Reg No', 'Phone', 'Email', 'Role', 'Payment Status', 'Club', 'Joined'])

    memberships = Membership.objects.select_related('student', 'club').all()

    for m in memberships:
        writer.writerow([
            m.student.get_full_name(),
            m.student.registration_number,
            m.student.phone_number,
            m.student.email,
            m.role,
            m.payment_status,
            m.club.name,
            m.joined_date.strftime("%Y-%m-%d %H:%M"),
        ])

    return response

@login_required
def process_membership_payment(request, club_id):
    """Process M-Pesa payment for club membership"""
    if request.method != 'POST':
        messages.error(request, 'Invalid request method.')
        return redirect('pay_membership', club_id=club_id)
    
    club = get_object_or_404(Club, id=club_id)
    phone_number = request.POST.get('phone_number', '').strip()
    
    # Get or create membership
    membership, created = Membership.objects.get_or_create(
        student=request.user,
        club=club,
        defaults={'payment_status': 'pending', 'role': 'member'}
    )
    
    if membership.payment_status == 'paid':
        messages.info(request, 'You have already paid for this membership.')
        return redirect('club_detail', club_id=club_id)
    
    # TEST MODE - Skip actual M-Pesa
    if TEST_MODE:
        # Simulate successful payment
        transaction = Transaction.objects.create(
            user=request.user,
            transaction_type='membership',
            amount=club.membership_fee,
            phone_number=phone_number,
            merchant_request_id=f'TEST-{timezone.now().timestamp()}',
            checkout_request_id=f'TEST-{timezone.now().timestamp()}',
            membership=membership,
            status='completed',
            mpesa_receipt_number=f'TEST{timezone.now().strftime("%Y%m%d%H%M%S")}',
            completed_at=timezone.now()
        )
        
        # Update membership
        membership.payment_status = 'paid'
        membership.save()
        
        messages.success(request, 'TEST MODE: Payment simulated successfully!')
        return redirect('payment_status', transaction_id=transaction.id)
    
    # REAL M-PESA CODE (when TEST_MODE = False)
    # ... rest of the code


# ==========================================
# M-PESA CALLBACK
# ==========================================
@csrf_exempt
def mpesa_callback(request):
    """Handle M-Pesa payment callback"""

    if request.method != 'POST':
        return HttpResponse('Invalid request', status=400)

    try:
        callback_data = json.loads(request.body)
        result = callback_data.get('Body', {}).get('stkCallback', {})

        merchant_request_id = result.get('MerchantRequestID')
        checkout_request_id = result.get('CheckoutRequestID')
        result_code = result.get('ResultCode')

        # Find transaction
        transaction = Transaction.objects.get(checkout_request_id=checkout_request_id)

        if result_code == 0:
            # Successful
            callback_metadata = result.get('CallbackMetadata', {}).get('Item', [])
            mpesa_receipt = next(
                (item.get('Value') for item in callback_metadata if item.get('Name') == 'MpesaReceiptNumber'),
                None
            )

            transaction.status = 'completed'
            transaction.mpesa_receipt_number = mpesa_receipt
            transaction.completed_at = timezone.now()
            transaction.save()

            if transaction.membership:
                transaction.membership.payment_status = 'paid'
                transaction.membership.save()

            if transaction.event_registration:
                transaction.event_registration.payment_status = 'paid'
                transaction.event_registration.save()

        else:
            # Failed
            transaction.status = 'failed'
            transaction.save()

            if transaction.membership:
                transaction.membership.payment_status = 'failed'
                transaction.membership.save()

            if transaction.event_registration:
                transaction.event_registration.payment_status = 'failed'
                transaction.event_registration.save()

        return HttpResponse('Success')

    except Exception as e:
        print("Callback error:", e)
        return HttpResponse('Error', status=500)


# ==========================================
# PAYMENT STATUS PAGE
# ==========================================
@login_required
def payment_status(request, transaction_id):
    transaction = get_object_or_404(Transaction, id=transaction_id, user=request.user)
    return render(request, 'clubs/payment_status.html', {'transaction': transaction})


# ==========================================
# USER CLUBS + PAYMENT HISTORY
# ==========================================
@login_required
def my_clubs(request):
    memberships = Membership.objects.filter(student=request.user).select_related('club')
    return render(request, 'clubs/my_clubs.html', {'memberships': memberships})


@login_required
def payment_history(request):
    transactions = Transaction.objects.filter(user=request.user).order_by('-created_at')
    return render(request, 'clubs/payment_history.html', {'transactions': transactions})


# ==========================================
# HOME PAGE
# ==========================================
def home(request):
    clubs = Club.objects.all()[:6]
    upcoming_events = Event.objects.filter(date__gte=timezone.now()).order_by('date')[:4]
    return render(request, 'home.html', {'clubs': clubs, 'upcoming_events': upcoming_events})


# ==========================================
# AUTHENTICATION
# ==========================================
def login_view(request):
    if request.user.is_authenticated:
        return redirect('dashboard')

    if request.method == 'POST':
        username = request.POST.get('username')
        password = request.POST.get('password')

        user = authenticate(request, username=username, password=password)

        if user is None:
            # Try registration number
            try:
                user_obj = User.objects.get(registration_number=username)
                user = authenticate(request, username=user_obj.username, password=password)
            except User.DoesNotExist:
                pass

        if user:
            login(request, user)
            messages.success(request, f'Welcome back, {user.get_full_name()}!')

            return redirect('admin_dashboard' if user.role == 'club_admin' else 'dashboard')

        messages.error(request, 'Invalid username/registration number or password.')

    return render(request, 'auth/login.html')



def register_view(request):
    """Handle user registration"""
    if request.user.is_authenticated:
        return redirect('dashboard')
    
    if request.method == 'POST':
        # Get form data
        first_name = request.POST.get('first_name')
        last_name = request.POST.get('last_name')
        username = request.POST.get('username')
        email = request.POST.get('email')
        registration_number = request.POST.get('registration_number')
        phone_number = request.POST.get('phone_number')
        course = request.POST.get('course')
        year_of_study = request.POST.get('year_of_study')
        password1 = request.POST.get('password1')
        password2 = request.POST.get('password2')
        
        # NEW: Get role and club selection
        role = request.POST.get('role', 'student')
        club_id = request.POST.get('club_id')
        position = request.POST.get('position')  # For club admins
        
        # Validation
        if password1 != password2:
            messages.error(request, 'Passwords do not match.')
            return render(request, 'auth/register.html', {'clubs': Club.objects.all()})
        
        if User.objects.filter(username=username).exists():
            messages.error(request, 'Username already exists.')
            return render(request, 'auth/register.html', {'clubs': Club.objects.all()})
        
        if User.objects.filter(email=email).exists():
            messages.error(request, 'Email already exists.')
            return render(request, 'auth/register.html', {'clubs': Club.objects.all()})
        
        if User.objects.filter(registration_number=registration_number).exists():
            messages.error(request, 'Registration number already exists.')
            return render(request, 'auth/register.html', {'clubs': Club.objects.all()})
        
        # Role-specific validation
        if role == 'club_admin':
            if not club_id:
                messages.error(request, 'Please select a club to administer.')
                return render(request, 'auth/register.html', {'clubs': Club.objects.all()})
            
            if not position:
                messages.error(request, 'Please select your position in the club.')
                return render(request, 'auth/register.html', {'clubs': Club.objects.all()})
            
            # Check if club already has someone in this position
            club = Club.objects.get(id=club_id)
            
            if position == 'president':
                existing_president = Membership.objects.filter(
                    club=club,
                    role='president'
                ).exists()
                
                if existing_president:
                    messages.error(request, f'{club.name} already has a President.')
                    return render(request, 'auth/register.html', {'clubs': Club.objects.all()})
            
            elif position in ['admin', 'secretary', 'treasurer']:
                existing_role = Membership.objects.filter(
                    club=club,
                    role=position
                ).exists()
                
                if existing_role:
                    messages.error(request, f'{club.name} already has a {position.title()}.')
                    return render(request, 'auth/register.html', {'clubs': Club.objects.all()})
        
        elif role == 'patron':
            if not club_id:
                messages.error(request, 'Please select a club to be patron of.')
                return render(request, 'auth/register.html', {'clubs': Club.objects.all()})
            
            # Check if club already has a patron
            club = Club.objects.get(id=club_id)
            if club.patron:
                messages.error(request, f'{club.name} already has a Patron: {club.patron.get_full_name()}')
                return render(request, 'auth/register.html', {'clubs': Club.objects.all()})
        
        # Create user
        user = User.objects.create_user(
            username=username,
            email=email,
            password=password1,
            first_name=first_name,
            last_name=last_name,
            registration_number=registration_number,
            phone_number=phone_number,
            course=course,
            year_of_study=int(year_of_study) if year_of_study else None,
            role=role  # Set the role
        )
        
        # Handle club assignment based on role
        if role == 'club_admin' and club_id:
            club = Club.objects.get(id=club_id)
            
            # Create admin membership
            Membership.objects.create(
                student=user,
                club=club,
                role=position,  # president, admin, secretary, or treasurer
                payment_status='paid'  # Admins don't pay
            )
            
            messages.success(request, f'Registration successful! You are now {position.title()} of {club.name}. Please login.')
        
        elif role == 'patron' and club_id:
            club = Club.objects.get(id=club_id)
            
            # Assign as patron
            club.patron = user
            club.save()
            
            # Also create admin membership
            Membership.objects.create(
                student=user,
                club=club,
                role='admin',
                payment_status='paid'
            )
            
            messages.success(request, f'Registration successful! You are now Patron of {club.name}. Please login.')
        
        else:
            messages.success(request, 'Registration successful! Please login.')
        
        return redirect('login')
    
    # GET request - show form with clubs
    clubs = Club.objects.all().order_by('name')
    
    context = {
        'clubs': clubs,
    }
    
    return render(request, 'auth/register.html', context)


def logout_view(request):
    logout(request)
    messages.info(request, 'Logged out successfully.')
    return redirect('home')


# ==========================================
# DASHBOARD
# ==========================================
@login_required
def dashboard(request):
    memberships = Membership.objects.filter(student=request.user)
    upcoming_events = Event.objects.filter(date__gte=timezone.now()).order_by('date')[:5]
    my_events = EventRegistration.objects.filter(student=request.user)

    clubs_count = memberships.filter(payment_status='paid').count()
    events_count = my_events.filter(payment_status='paid').count()

    total_spent = sum(m.club.membership_fee for m in memberships.filter(payment_status='paid'))
    total_spent += sum(e.event.price for e in my_events.filter(payment_status='paid'))

    context = {
        'clubs_count': clubs_count,
        'events_count': events_count,
        'total_spent': total_spent,
        'pending_payments': memberships.filter(payment_status='pending').count(),
        'my_memberships': memberships[:5],
        'upcoming_events': upcoming_events,
    }

    return render(request, 'clubs/dashboard.html', context)


# Update the profile view in clubs/views.py

@login_required
def profile(request):
    """User profile page"""
    # Get user's memberships
    memberships = Membership.objects.filter(
        student=request.user,
        payment_status='paid'
    )
    
    # Get user's events
    events = EventRegistration.objects.filter(
        student=request.user,
        payment_status='paid'
    )
    
    # Recent activity
    recent_memberships = memberships.order_by('-joined_date')[:5]
    recent_events = events.order_by('-registered_at')[:5]
    
    # Calculate stats
    clubs_count = memberships.count()
    events_count = events.count()
    
    total_spent = sum([m.club.membership_fee for m in memberships])
    total_spent += sum([e.event.price for e in events])
    
    context = {
        'clubs_count': clubs_count,
        'events_count': events_count,
        'total_spent': total_spent,
        'recent_memberships': recent_memberships,
        'recent_events': recent_events,
    }
    
    return render(request, 'clubs/profile.html', context)


@login_required
def update_profile(request):
    """Update user profile"""
    if request.method == 'POST':
        user = request.user
        user.first_name = request.POST.get('first_name')
        user.last_name = request.POST.get('last_name')
        user.email = request.POST.get('email')
        user.phone_number = request.POST.get('phone_number')
        user.course = request.POST.get('course')
        year = request.POST.get('year_of_study')
        user.year_of_study = int(year) if year else None
        user.save()
        
        messages.success(request, 'Profile updated successfully!')
    
    return redirect('profile')


@login_required
def change_password(request):
    """Change user password"""
    if request.method == 'POST':
        old_password = request.POST.get('old_password')
        new_password1 = request.POST.get('new_password1')
        new_password2 = request.POST.get('new_password2')
        
        # Check old password
        if not request.user.check_password(old_password):
            messages.error(request, 'Current password is incorrect.')
            return redirect('profile')
        
        # Check new passwords match
        if new_password1 != new_password2:
            messages.error(request, 'New passwords do not match.')
            return redirect('profile')
        
        # Change password
        request.user.set_password(new_password1)
        request.user.save()
        
        # Re-login user
        from django.contrib.auth import update_session_auth_hash
        update_session_auth_hash(request, request.user)
        
        messages.success(request, 'Password changed successfully!')
    
    return redirect('profile')


# ==========================================
# CLUB + EVENT STUB VIEWS (NO DUPLICATES!)
# ==========================================
@login_required
def club_list(request):
    clubs = Club.objects.all()
    return render(request, 'clubs/club_list.html', {'clubs': clubs})


# clubs/views.py

from django.shortcuts import render, redirect, get_object_or_404

@login_required
def club_detail(request, club_id):
    """Display detailed club information"""
    club = get_object_or_404(Club, id=club_id)
    
    # Check if user is a member
    is_member = Membership.objects.filter(
        student=request.user, 
        club=club, 
        payment_status='paid'
    ).exists()
    
    # Check if user has pending payment
    has_pending_payment = Membership.objects.filter(
        student=request.user, 
        club=club, 
        payment_status='pending'
    ).exists()
    
    # Get club events
    club_events = Event.objects.filter(club=club, date__gte=timezone.now()).order_by('date')
    
    # Get club members (only paid members)
    club_members = Membership.objects.filter(club=club, payment_status='paid')
    
    context = {
        'club': club,
        'is_member': is_member,
        'has_pending_payment': has_pending_payment,
        'club_events': club_events,
        'club_members': club_members,
        'upcoming_events_count': club_events.count(),
    }
    
    return render(request, 'clubs/club_detail.html', context)


@login_required
def event_list(request):
    return render(request, 'clubs/event_list.html')


@login_required
def event_detail(request, event_id):
    return render(request, 'clubs/event_detail.html')


@login_required
def my_events(request):
    return render(request, 'clubs/my_events.html')


def club_admin_required(view_func):
    """Decorator to check if user is club admin or patron"""
    @wraps(view_func)
    def wrapper(request, *args, **kwargs):
        if request.user.role not in ['club_admin', 'patron']:
            messages.error(request, 'You do not have administrator access.')
            return redirect('dashboard')
        return view_func(request, *args, **kwargs)
    return wrapper
@login_required
def admin_dashboard(request):
    """Club admin dashboard"""
    # Check if user is club admin
    if request.user.role != 'club_admin':
        messages.error(request, 'You do not have admin access.')
        return redirect('dashboard')
    
    # Get clubs where user is admin/patron
    admin_clubs = Club.objects.filter(
        Q(memberships__student=request.user, memberships__role__in=['admin', 'president']) |
        Q(patron=request.user)
    ).distinct()
    
    if not admin_clubs.exists():
        messages.warning(request, 'You are not an admin of any clubs yet.')
        return redirect('dashboard')
    
    # Get the first club (or selected club)
    club_id = request.GET.get('club_id')
    if club_id:
        club = get_object_or_404(Club, id=club_id)
    else:
        club = admin_clubs.first()
    
    # Get statistics
    total_members = Membership.objects.filter(club=club).count()
    paid_members = Membership.objects.filter(club=club, payment_status='paid').count()
    pending_members = Membership.objects.filter(club=club, payment_status='pending').count()
    
    # Calculate revenue
    total_revenue = paid_members * club.membership_fee
    
    # Get recent members
    recent_members = Membership.objects.filter(
        club=club
    ).select_related('student').order_by('-joined_date')[:10]
    
    # Get upcoming events
    upcoming_events = Event.objects.filter(
        club=club,
        date__gte=timezone.now()
    ).order_by('date')[:5]
    
    # Get recent transactions
    recent_transactions = Transaction.objects.filter(
        membership__club=club,
        status='completed'
    ).select_related('user').order_by('-completed_at')[:10]
    
    context = {
        'club': club,
        'admin_clubs': admin_clubs,
        'total_members': total_members,
        'paid_members': paid_members,
        'pending_members': pending_members,
        'total_revenue': total_revenue,
        'recent_members': recent_members,
        'upcoming_events': upcoming_events,
        'recent_transactions': recent_transactions,
    }
    
    return render(request, 'clubs/admin_dashboard.html', context)


@login_required

# def manage_members(request):
#     # Get all clubs where logged in user is patron (correct field)
#     clubs = Club.objects.filter(patron=request.user)

#     if not clubs.exists():
#         messages.error(request, "You are not assigned as a patron to any club.")
#         return redirect("dashboard")

#     # If only one club, auto-select
#     if clubs.count() == 1:
#         club = clubs.first()
#     else:
#         club_id = request.GET.get("club_id")
#         club = clubs.filter(id=club_id).first() if club_id else None

#     # Fetch members
#     members = club.memberships.all() if club else None

#     return render(request, "club/manage-members.html", {
#         "clubs": clubs,
#         "club": club,
#         "members": members
#     })
@login_required
def manage_members(request):
    # Get clubs where the user is a patron
    clubs = Club.objects.filter(patron=request.user)

    if not clubs.exists():
        messages.error(request, "You are not assigned as a patron to any club.")
        return redirect("dashboard")

    # Automatically pick the first club if multiple exist
    club = clubs.first()

    # Fetch members correctly
    members = club.memberships.select_related("student").all()

    # Statistics
    total_members = members.count()
    paid_members = members.filter(payment_status="paid").count()
    pending_members = members.filter(payment_status="pending").count()

    return render(request, "club/manage-members.html", {
        "clubs": clubs,
        "club": club,
        "members": members,
        "total_members": total_members,
        "paid_members": paid_members,
        "pending_members": pending_members,
        "search_query": "",
        "status_filter": "",
    })



@login_required
def manage_events(request):
    """Manage club events without using club_id in URL"""
    
    if request.user.role != 'club_admin':
        messages.error(request, 'You do not have admin access.')
        return redirect('dashboard')

    # Get all clubs the user manages
    clubs = Club.objects.filter(patron=request.user)

    if not clubs.exists():
        messages.error(request, 'You are not assigned to any club.')
        return redirect('dashboard')

    selected_club = None

    # Auto-select if only one club
    if clubs.count() == 1:
        selected_club = clubs.first()

    # Allow POST selection if multiple clubs
    elif request.method == 'POST':
        club_name = request.POST.get('club_name')
        selected_club = clubs.filter(name=club_name).first()

    # Get events for the selected club
    events = Event.objects.filter(club=selected_club).order_by('-date') if selected_club else None

    context = {
        'clubs': clubs,
        'club': selected_club,
        'events': events,
    }

    return render(request, 'clubs/manage_events.html', context)


@login_required
def create_event(request, club_id):
    """Create a new event"""
    if request.user.role != 'club_admin':
        messages.error(request, 'You do not have admin access.')
        return redirect('dashboard')
    
    club = get_object_or_404(Club, id=club_id)
    
    if request.method == 'POST':
        title = request.POST.get('title')
        description = request.POST.get('description')
        date_str = request.POST.get('date')
        location = request.POST.get('location')
        price = request.POST.get('price', 0)
        max_attendees = request.POST.get('max_attendees')
        
        # Parse date
        from datetime import datetime
        event_date = datetime.strptime(date_str, '%Y-%m-%dT%H:%M')
        
        # Create event
        event = Event.objects.create(
            club=club,
            title=title,
            description=description,
            date=event_date,
            location=location,
            price=price if price else 0,
            max_attendees=max_attendees if max_attendees else None,
            created_by=request.user
        )
        
        messages.success(request, f'Event "{title}" created successfully!')
        return redirect('manage_events') + f'?club_id={club.id}'
    
    context = {
        'club': club,
    }
    
    return render(request, 'clubs/create_event.html', context)


@login_required
def announcements(request):
    """Manage club announcements"""
    if request.user.role != 'club_admin':
        messages.error(request, 'You do not have admin access.')
        return redirect('dashboard')
    
    # Get club
    club_id = request.GET.get('club_id')
    if not club_id:
        messages.error(request, 'Please select a club.')
        return redirect('admin_dashboard')
    
    club = get_object_or_404(Club, id=club_id)
    
    # Handle announcement creation
    if request.method == 'POST':
        title = request.POST.get('title', '')
        content = request.POST.get('content', '')
        
        if title and content:
            Announcement.objects.create(
                club=club,
                title=title,
                content=content,
                posted_by=request.user
            )
            
            messages.success(request, 'Announcement posted successfully!')
        else:
            messages.error(request, 'Please fill in all fields.')
        
        # Simple redirect with query parameter
        return redirect('announcements') + f'?club_id={club.id}'
    
    # Get announcements
    club_announcements = Announcement.objects.filter(
        club=club
    ).order_by('-created_at')
    
    context = {
        'club': club,
        'announcements': club_announcements,
    }
    
    return render(request, 'clubs/announcements.html', context)
@login_required

def manage_clubs(request):
    admin_clubs = Club.objects.filter(
        Q(memberships__student=request.user,
          memberships__role__in=['admin', 'patron', 'president']) |
        Q(patron=request.user)
    ).distinct()

    clubs_with_stats = []

    for club in admin_clubs:
        members = club.memberships.all()
        revenue = members.filter(payment_status='paid', transaction__isnull=False)\
                         .aggregate(total=Sum('transaction__amount'))['total'] or 0

        clubs_with_stats.append({
            'club': club,
            'total_members': members.count(),
            'paid_members': members.filter(payment_status='paid').count(),
            'upcoming_events': club.events.filter(date__gte=now()).count(),
            'revenue': revenue,
        })

    context = {
        'clubs_with_stats': clubs_with_stats,
    }

    return render(request, 'clubs/manage_clubs.html', context)
# @login_required
# def manage_clubs(request):
#     return render(request, 'clubs/manage_clubs.html')


@login_required
def manage_events(request):
    return render(request, 'clubs/manage_events.html')


@login_required
def manage_members(request):
    return render(request, 'clubs/manage_members.html')


@login_required
def announcements(request):
    return render(request, 'clubs/announcements.html')
# Add to clubs/views.py

@login_required
def event_list(request):
    """Display all upcoming events"""
    # Get all upcoming events
    events = Event.objects.filter(
        date__gte=timezone.now()
    ).select_related('club').order_by('date')
    
    # Filter by club if specified
    club_id = request.GET.get('club')
    if club_id:
        events = events.filter(club_id=club_id)
    
    # Filter by category
    category = request.GET.get('category')
    if category:
        events = events.filter(club__category=category)
    
    # Get all clubs for filter dropdown
    clubs = Club.objects.all()
    
    context = {
        'events': events,
        'clubs': clubs,
        'selected_club': club_id,
        'selected_category': category,
    }
    
    return render(request, 'clubs/event_list.html', context)


@login_required
def event_detail(request, event_id):
    """Display event details"""
    event = get_object_or_404(Event, id=event_id)
    
    # Check if user is club member
    is_member = Membership.objects.filter(
        student=request.user,
        club=event.club,
        payment_status='paid'
    ).exists()
    
    # Check if user is already registered
    is_registered = EventRegistration.objects.filter(
        student=request.user,
        event=event
    ).exists()
    
    # Get registration details if exists
    registration = EventRegistration.objects.filter(
        student=request.user,
        event=event
    ).first()
    
    context = {
        'event': event,
        'is_member': is_member,
        'is_registered': is_registered,
        'registration': registration,
    }
    
    return render(request, 'clubs/event_detail.html', context)


@login_required
def register_for_event(request, event_id):
    """Register student for an event"""
    event = get_object_or_404(Event, id=event_id)
    
    # Check if user is club member
    is_member = Membership.objects.filter(
        student=request.user,
        club=event.club,
        payment_status='paid'
    ).exists()
    
    if not is_member:
        messages.error(request, 'You must be a club member to register for events.')
        return redirect('event_detail', event_id=event_id)
    
    # Check if already registered
    existing_registration = EventRegistration.objects.filter(
        student=request.user,
        event=event
    ).first()
    
    if existing_registration:
        if existing_registration.payment_status == 'paid':
            messages.info(request, 'You are already registered for this event.')
            return redirect('event_detail', event_id=event_id)
        else:
            messages.info(request, 'Please complete your event payment.')
            return redirect('pay_event', event_id=event_id)
    
    # Check if event is full
    if event.max_attendees and event.attendee_count >= event.max_attendees:
        messages.error(request, 'Sorry, this event is full.')
        return redirect('event_detail', event_id=event_id)
    
    # Create registration
    registration = EventRegistration.objects.create(
        student=request.user,
        event=event,
        payment_status='pending'
    )
    
    # If event is free, activate immediately
    if event.price == 0:
        registration.payment_status = 'paid'
        registration.save()
        messages.success(request, f'Successfully registered for {event.title}!')
        return redirect('event_detail', event_id=event_id)
    
    # Otherwise, redirect to payment
    messages.info(request, f'Please pay the event fee of KES {event.price}.')
    return redirect('pay_event', event_id=event_id)


@login_required
def pay_event(request, event_id):
    """Display payment page for event"""
    event = get_object_or_404(Event, id=event_id)
    
    # Get registration
    registration = get_object_or_404(
        EventRegistration,
        student=request.user,
        event=event
    )
    
    if registration.payment_status == 'paid':
        messages.info(request, 'You have already paid for this event.')
        return redirect('event_detail', event_id=event_id)
    
    context = {
        'event': event,
        'registration': registration,
    }
    
    return render(request, 'clubs/pay_event.html', context)


@login_required
def process_event_payment(request, event_id):
    """Process M-Pesa payment for event"""
    if request.method != 'POST':
        messages.error(request, 'Invalid request method.')
        return redirect('pay_event', event_id=event_id)
    
    event = get_object_or_404(Event, id=event_id)
    phone_number = request.POST.get('phone_number', '').strip()
    
    # Validate phone number
    if not phone_number or len(phone_number) != 12 or not phone_number.startswith('254'):
        messages.error(request, 'Invalid phone number. Use format: 254712345678')
        return redirect('pay_event', event_id=event_id)
    
    # Get registration
    registration = get_object_or_404(
        EventRegistration,
        student=request.user,
        event=event
    )
    
    if registration.payment_status == 'paid':
        messages.info(request, 'You have already paid for this event.')
        return redirect('event_detail', event_id=event_id)
    
    # TEST MODE - Simulate payment
    if TEST_MODE:
        transaction = Transaction.objects.create(
            user=request.user,
            transaction_type='event',
            amount=event.price,
            phone_number=phone_number,
            merchant_request_id=f'TEST-{timezone.now().timestamp()}',
            checkout_request_id=f'TEST-{timezone.now().timestamp()}',
            event_registration=registration,
            status='completed',
            mpesa_receipt_number=f'TEST{timezone.now().strftime("%Y%m%d%H%M%S")}',
            completed_at=timezone.now()
        )
        
        registration.payment_status = 'paid'
        registration.save()
        
        messages.success(request, 'TEST MODE: Payment simulated successfully!')
        return redirect('payment_status', transaction_id=transaction.id)
    
    # REAL M-PESA CODE
    current_site = get_current_site(request)
    callback_url = f"http://{current_site.domain}/payment/callback/"
    
    mpesa = MpesaAPI()
    
    result = mpesa.stk_push(
        phone_number=phone_number,
        amount=event.price,
        account_reference=f"EVENT-{event.id}",
        transaction_desc=f"Ticket for {event.title}",
        callback_url=callback_url
    )
    
    if result.get('success'):
        transaction = Transaction.objects.create(
            user=request.user,
            transaction_type='event',
            amount=event.price,
            phone_number=phone_number,
            merchant_request_id=result.get('merchant_request_id'),
            checkout_request_id=result.get('checkout_request_id'),
            event_registration=registration,
            status='pending'
        )
        
        messages.success(request, 'Payment request sent! Check your phone.')
        return redirect('payment_status', transaction_id=transaction.id)
    else:
        messages.error(request, f"Payment failed: {result.get('message')}")
        return redirect('pay_event', event_id=event_id)


@login_required
def my_events(request):
    """Display user's registered events"""
    registrations = EventRegistration.objects.filter(
        student=request.user
    ).select_related('event', 'event__club').order_by('-registered_at')
    
    context = {
        'registrations': registrations,
    }
    
    return render(request, 'clubs/my_events.html', context)
@login_required
def join_club(request, club_id):
    """Handle club joining request"""
    club = get_object_or_404(Club, id=club_id)
    
    # Check if already a member
    existing_membership = Membership.objects.filter(
        student=request.user,
        club=club
    ).first()
    
    if existing_membership:
        if existing_membership.payment_status == 'paid':
            messages.info(request, 'You are already a member of this club.')
            return redirect('club_detail', club_id=club.id)
        else:
            # Has pending payment, redirect to payment
            messages.info(request, 'Please complete your membership payment.')
            return redirect('pay_membership', club_id=club.id)
    
    # Create new membership with pending status
    membership = Membership.objects.create(
        student=request.user,
        club=club,
        payment_status='pending',
        role='member'
    )
    
    # If club is free, activate immediately
    if club.membership_fee == 0:
        membership.payment_status = 'paid'
        membership.save()
        messages.success(request, f'Welcome to {club.name}! You are now a member.')
        return redirect('club_detail', club_id=club.id)
    
    # Otherwise, redirect to payment
    messages.info(request, f'Please pay the membership fee of KES {club.membership_fee}.')
    return redirect('pay_membership', club_id=club.id)


@login_required
def pay_membership(request, club_id):
    """Display payment page for club membership"""
    club = get_object_or_404(Club, id=club_id)
    
    # Get membership
    membership = get_object_or_404(
        Membership,
        student=request.user,
        club=club
    )
    
    if membership.payment_status == 'paid':
        messages.info(request, 'You have already paid for this membership.')
        return redirect('club_detail', club_id=club.id)
    
    context = {
        'club': club,
        'membership': membership,
    }
    
    return render(request, 'clubs/pay_membership.html', context)
# clubs/views.py - Add this helper view

from django.http import JsonResponse

@login_required
def check_club_positions(request, club_id):
    """Check which positions are available in a club"""
    
    club = get_object_or_404(Club, id=club_id)
    
    # Check which positions are taken
    taken_positions = Membership.objects.filter(
        club=club,
        role__in=['president', 'admin', 'secretary', 'treasurer']
    ).values_list('role', flat=True)
    
    # Check if patron exists
    has_patron = club.patron is not None
    
    available = {
        'president': 'president' not in taken_positions,
        'admin': 'admin' not in taken_positions,
        'secretary': 'secretary' not in taken_positions,
        'treasurer': 'treasurer' not in taken_positions,
        'patron': not has_patron,
        'club_name': club.name,
    }
    
    return JsonResponse(available)