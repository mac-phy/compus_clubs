# clubs/urls.py

from django.urls import path
from . import views

urlpatterns = [
    # Authentication
    path('', views.home, name='home'),
    path('login/', views.login_view, name='login'),
    path('register/', views.register_view, name='register'),
    path('logout/', views.logout_view, name='logout'),
    
    # Dashboard
    path('dashboard/', views.dashboard, name='dashboard'),
    path('profile/', views.profile, name='profile'),

    path('profile/', views.profile, name='profile'),
    path('profile/update/', views.update_profile, name='update_profile'),
    path('profile/change-password/', views.change_password, name='change_password'),
    
    
    # Clubs (we'll add these next)
    path('clubs/', views.club_list, name='club_list'),
    path('clubs/<int:club_id>/', views.club_detail, name='club_detail'),
    path('clubs/<int:club_id>/join/', views.join_club, name='join_club'),  
    path('clubs/<int:club_id>/pay/', views.pay_membership, name='pay_membership'),
    path('clubs/<int:club_id>/process-payment/', views.process_membership_payment, name='process_membership_payment'),
    path('clubs/<int:club_id>/create-event/', views.create_event, name='create_event'),
    path('my-clubs/', views.my_clubs, name='my_clubs'),
    
    # Events (we'll add these next)
    path('events/', views.event_list, name='event_list'),
    path('events/<int:event_id>/', views.event_detail, name='event_detail'),
    path('events/<int:event_id>/register/', views.register_for_event, name='register_for_event'),
    path('events/<int:event_id>/pay/', views.pay_event, name='pay_event'),
    path('events/<int:event_id>/process-payment/', views.process_event_payment, name='process_event_payment'),
    path('my-events/', views.my_events, name='my_events'),
    
    # Payments (we'll add these next)
    path('payment-history/', views.payment_history, name='payment_history'),
    
    # Add after the payment/callback/ line
    path('payment/status/<int:transaction_id>/', views.payment_status, name='payment_status'),
    # clubs/urls.py
    path('clubs/<int:club_id>/check-positions/', views.check_club_positions, name='check_club_positions'),
    # Admin views (we'll add these next)
    path('admin-dashboard/', views.admin_dashboard, name='admin_dashboard'),
    path('manage-clubs/', views.manage_clubs, name='manage_clubs'),
    path('manage-events/', views.manage_events, name='manage_events'),
    path('manage-members/', views.manage_members, name='manage_members'),
    path('export-members/', views.export_members, name='export_members'),
    path('announcements/', views.announcements, name='announcements'),
]