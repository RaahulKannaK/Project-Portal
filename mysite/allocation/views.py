
import json,os,time,re
from django.urls import reverse
from django.shortcuts import render,get_object_or_404, redirect # type: ignore
from django.contrib import messages # type: ignore
from django.contrib.auth import logout # type: ignore
from django.http import JsonResponse, StreamingHttpResponse, Http404 # type: ignore
from urllib.request import Request as URLRequest, urlopen
from .models import ReviewDocumentRemark
from .models import Student, Mentor_Login, Stu_Login,Team,Mentor,AllocationResult,Coordinator_Login,HOD,HOD_Login,ImportJob,ReviewStage,ReviewDocumentRequirement,ProjectFile,ProjectDocument
from django.conf import settings # type: ignore
from .train import allocate_mentors_ml
from django.views.decorators.csrf import csrf_exempt # type: ignore
from docx import Document # type: ignore
from django.http import FileResponse, Http404

from django.shortcuts import render, redirect, get_object_or_404
from django.contrib import messages
from .models import Team, ApprovedTeam, ModifyRequest,ProjectRemarks



# ---------------------
# Domain Normalization
# ---------------------
DOMAIN_MAP = {
    "AI": "Artificial Intelligence",
    "ARTIFICIAL INTELLIGENCE": "Artificial Intelligence",

    "ML": "Machine Learning",
    "MACHINE LEARNING": "Machine Learning",

    "BW": "Blockchain",
    "BLOCKCHAIN": "Blockchain",

    "CYS": "Cybersecurity",
    "CYBERSECURITY": "Cybersecurity",

    "CD": "Cloud DevOps",
    "CLOUD DEVOPS": "Cloud DevOps",

    "DS": "Data Science",
    "DATA SCIENCE": "Data Science",

    "FS": "Full Stack",
    "FULL STACK": "Full Stack",
}


def get_class_from_roll(roll):
    if roll.startswith("24UCS1"): return "CSE-A"
    elif roll.startswith("24UCS2"): return "CSE-B"
    elif roll.startswith("24UIT"): return "IT"
    elif roll.startswith("24UECE"): return "ECE"
    return "Unknown"


def normalize_domain(text: str):
    if not text:
        return ""
    cleaned = text.strip().upper()
    return DOMAIN_MAP.get(cleaned, cleaned.title())


def normalize_experience(exp: str):
    if not exp:
        return "Beginner"
    exp = exp.strip().lower()
    return "Expert" if "expert" in exp else "Beginner"


# ---------------------
# Login & Dashboards
# ---------------------
def login_view(request):
    if request.method == "POST":
        role = request.POST.get("role")
        username = request.POST.get("username")
        password = request.POST.get("password")

        if role == "student":
            try:
                login_data = Stu_Login.objects.get(username=username, password=password)
                student = Student.objects.get(student_id=username)
                request.session.update({
                    "student_id": student.student_id,
                    "student_name": student.name,
                    "student_cgpa": str(student.cgpa),
                    "student_class": get_class_from_roll(username)
                })
                return redirect("student_dashboard")
            except (Stu_Login.DoesNotExist, Student.DoesNotExist):
                messages.error(request, "Invalid student credentials or profile not found")

        elif role == "mentor":
            try:
                mentor = Mentor_Login.objects.get(username=username, password=password)
                request.session.update({
                    "mentor_id": mentor.id,
                    "username": mentor.username,
                    "mentor_name": mentor.name
                })
                return redirect("mentor_dashboard")
            except Mentor_Login.DoesNotExist:
                messages.error(request, "Invalid mentor credentials")

        elif role == "hod":
            try:
                hod = HOD_Login.objects.get(username=username, password=password)
                request.session.update({
                    "hod_id": hod.id,
                    "username": hod.username,
                    "hod_name": hod.name
                })
                return redirect("hod_dashboard")
            except HOD_Login.DoesNotExist:
                messages.error(request, "Invalid HOD credentials")

        elif role == "coordinator":
            try:
                coordinator = Coordinator_Login.objects.get(username=username, password=password)
                request.session.update({
                    "coordinator_id": coordinator.id,
                    "username": coordinator.username,
                    "mentor_name": coordinator.name
                })
                return redirect("coordinator_dashboard")
            except Coordinator_Login.DoesNotExist:
                messages.error(request, "Invalid coordinator credentials")

        else:
            messages.error(request, "Invalid role selected")

    return render(request, "accounts/login.html")
# =========================
# HOD AUTHENTICATION HELPER
# =========================

def get_hod_session(request):
    """Get HOD info from session"""
    hod_id = request.session.get("coordinator_id")
    username = request.session.get("username")
    hod_name = request.session.get("mentor_name")
    return {
        'id': hod_id,
        'username': username,
        'name': hod_name
    }
from django.shortcuts import render, redirect
from django.utils import timezone
from .models import AnnouncementStatus, Stu_Login

def student_dashboard(request):
    # ===============================
    # SESSION CHECK
    # ===============================
    student_id = request.session.get("student_id")
    username = request.session.get("username")
    student_name = request.session.get("student_name")

    if not student_id:
        return redirect("login")

    password_updated = False
    password_error = None

    # ===============================
    # PASSWORD RESET HANDLER
    # ===============================
    if request.method == "POST" and request.POST.get("action") == "reset_password":
        new_password = request.POST.get("new_password")
        confirm_password = request.POST.get("confirm_password")

        if not new_password or not confirm_password:
            password_error = "Both fields are required."
        elif new_password != confirm_password:
            password_error = "Passwords do not match."
        else:
            try:
                user = Stu_Login.objects.get(username=username)
                user.password = new_password  # ⚠️ plain text as per your current setup
                user.save()
                password_updated = True
            except Stu_Login.DoesNotExist:
                password_error = "User not found."

    # ===============================
    # FETCH ANNOUNCEMENTS FOR STUDENT
    # ===============================
    announcements = AnnouncementStatus.objects.filter(
        receiver_role="student",
        receiver_id=student_id
    ).select_related("announcement").order_by("-announcement__created_at")

    unread_announcement_count = announcements.filter(seen_at__isnull=True).count()

    # Find the student's registered team and surface a domain-update notice
    # to every member of that team, not only the original team creator.
    student_team = None
    normalized_student_id = str(student_id or "").strip().casefold()
    for candidate in Team.objects.only(
        "id", "project_title", "domain", "members", "member_names",
        "leader_id", "student_class", "status", "needs_update_domain",
        "needs_update_problem", "needs_update_members", "needs_update_class", "modification_reason"
    ):
        candidate_ids = [
            part.strip() for part in re.split(r"[,;|\n\r]+", candidate.members or "")
            if part.strip()
        ]
        if normalized_student_id and any(
            member.casefold() == normalized_student_id for member in candidate_ids
        ):
            student_team = candidate
            break
    domain_update_count = (
        int(bool(student_team.needs_update_domain)) + int(bool(student_team.needs_update_class))
        if student_team else 0
    )

    # ===============================
    # RENDER DASHBOARD
    # ===============================
    return render(request, "student/stu_dash.html", {
        "student_name": student_name,
        "username": username,
        "student_id": student_id,
        "announcements": announcements,
        "unread_announcement_count": unread_announcement_count,
        "student_team": student_team,
        "domain_update_count": domain_update_count,
        "password_updated": password_updated,
        "password_error": password_error,
    })


from django.views.decorators.http import require_POST

@require_POST
def mark_student_notifications_seen(request):
    student_id = request.session.get("student_id")
    if not student_id:
        return JsonResponse({"status": "error"}, status=403)
    updated = AnnouncementStatus.objects.filter(
        receiver_role="student", receiver_id=student_id, seen_at__isnull=True
    ).update(seen_at=timezone.now())
    return JsonResponse({"status": "ok", "updated": updated})


@require_POST
def acknowledge_announcement(request, status_id):
    status = get_object_or_404(
        AnnouncementStatus,
        id=status_id,
        receiver_role="student"
    )

    if status.acknowledged_at is None:
        status.acknowledged_at = timezone.now()
        status.save()

    return redirect("student_dashboard")

from django.shortcuts import render
from allocation.models import AllocationResult, Team, ProjectDocument, ZerothReviewRemark

def mentor_dashboard(request):
    # ===============================
    # SESSION CHECK
    # ===============================
    mentor_name = request.session.get("mentor_name")
    username = request.session.get("username")

    if not mentor_name:
        return redirect("mentor_login")

    # ===============================
    # PASSWORD RESET HANDLER
    # ===============================
    password_updated = False
    password_error = None

    if request.method == "POST" and request.POST.get("action") == "reset_password":
        new_password = request.POST.get("new_password")
        confirm_password = request.POST.get("confirm_password")

        if not new_password or not confirm_password:
            password_error = "Both fields are required."
        elif new_password != confirm_password:
            password_error = "Passwords do not match."
        else:
            try:
                user = Mentor_Login.objects.get(username=username)
                user.password = new_password  # ⚠️ plain text as per your current setup
                user.save()
                password_updated = True
            except Mentor_Login.DoesNotExist:
                password_error = "User not found."

    # ===============================
    # FETCH ALLOCATIONS & TEAM DETAILS
    # ===============================
    allocations = AllocationResult.objects.filter(mentor_name=mentor_name).order_by("-id")
    team_details = []
    seen_team_titles = set()

    # Define review stages mapping
    review_stages = ["zeroth", "first", "second", "third"]

    for alloc in allocations:
        import re
        import unicodedata
        title_key = " ".join(re.sub(
            r"[^\w]+", " ",
            unicodedata.normalize("NFKC", str(alloc.team_name or "")).casefold()
        ).split())
        if not title_key or title_key in seen_team_titles:
            continue
        seen_team_titles.add(title_key)

        team = Team.objects.filter(project_title__iexact=alloc.team_name).first()
        if not team:
            continue

        members = list(zip(
            team.member_names.split(","),
            team.members.split(",")
        ))

        # ---- Documents for ALL review stages ----
        all_documents = {}
        
        for stage in review_stages:
            # Get documents where review_stage matches the stage name
            documents = ProjectDocument.objects.filter(
                team_name=team.project_title,
                review_stage=stage
            )
            doc_map = {}
            for d in documents:
                doc_map[d.doc_type] = d
            all_documents[stage] = doc_map

        # ---- Remarks for ALL review stages ----
        # Using file_type field to store review stage since no review_stage field exists
        all_remarks = {}
        
        for stage in review_stages:
            remarks = ZerothReviewRemark.objects.filter(
                team_name=team.project_title,
                mentor_name=mentor_name,
                file_type=stage  # Using existing file_type field to identify review stage
            )
            remark_map = {r.heading: r for r in remarks}
            all_remarks[stage] = remark_map

        team_details.append({
            "project_title": team.project_title,
            "domain": team.domain,
            "members": members,
            "documents": all_documents,  # All 4 stages: zeroth, first, second, third
            "remarks": all_remarks,      # All 4 stages
        })

    # ===============================
    # ANNOUNCEMENTS & CIRCULARS FOR THIS MENTOR
    # ===============================
    announcements = AnnouncementStatus.objects.filter(
        receiver_role="mentor",
        receiver_id=username
    ).select_related("announcement").order_by("-announcement__created_at")
    unread_announcement_count = announcements.filter(seen_at__isnull=True).count()

    # ===============================
    # RENDER DASHBOARD
    # ===============================
    return render(request, "mentor/men_dash.html", {
        "mentor_name": mentor_name,
        "username": username,
        "team_details": team_details,
        "announcements": announcements,
        "announcement_count": announcements.count(),
        "unread_announcement_count": unread_announcement_count,
        "password_updated": password_updated,
        "password_error": password_error,
    })

def mentor_announcements(request):
    mentor_name = request.session.get("mentor_name")
    username = request.session.get("username")
    if not mentor_name or not username:
        return redirect("mentor_login")

    announcements = AnnouncementStatus.objects.filter(
        receiver_role="mentor",
        receiver_id=username
    ).select_related("announcement").order_by("-announcement__created_at")
    announcements.filter(seen_at__isnull=True).update(seen_at=timezone.now())

    return render(request, "mentor/announcements.html", {
        "mentor_name": mentor_name,
        "announcements": announcements,
    })



@require_POST
def mark_mentor_notifications_seen(request):
    """Mark the signed-in mentor's announcement notifications as seen."""
    mentor_name = request.session.get("mentor_name")
    username = request.session.get("username")
    if not mentor_name or not username:
        return JsonResponse({"success": False, "error": "Mentor session expired."}, status=401)

    updated = AnnouncementStatus.objects.filter(
        receiver_role="mentor", receiver_id=username, seen_at__isnull=True
    ).update(seen_at=timezone.now())
    return JsonResponse({"success": True, "updated": updated})


def hod_dashboard(request):
    """Complete HOD Dashboard with full system overview"""
    hod_info = get_hod_session(request)
    if not hod_info['id']:
        return redirect("login")
    
    # Dashboard Statistics
    stats = {
        'total_students': Student.objects.count(),
        'total_mentors': Mentor.objects.count(),
        'total_teams': Team.objects.count(),
        'total_coordinators': Coordinator_Login.objects.count(),
        'approved_teams': Team.objects.filter(status='approved').count(),
        'pending_teams': Team.objects.filter(status='pending').count(),
        'pending_update_teams': Team.objects.filter(status='pending_update').count(),
        'total_allocations': AllocationResult.objects.count(),
        'unallocated_teams': Team.objects.exclude(
            project_title__in=AllocationResult.objects.values_list('team_name', flat=True)
        ).count(),
    }
    
    # Recent Activity
    recent_teams = Team.objects.all().order_by('-created_at')[:5]
    recent_allocations = AllocationResult.objects.all().order_by('-allocated_at')[:5]
    
    # Domain distribution for chart
    domain_stats = {}
    for team in Team.objects.exclude(domain__isnull=True).exclude(domain=''):
        domain = team.domain.strip().upper()
        domain_stats[domain] = domain_stats.get(domain, 0) + 1
    
    # Mentor workload
    mentor_workload = []
    for mentor in Mentor.objects.all():
        alloc_count = AllocationResult.objects.filter(mentor_name=mentor.name).count()
        mentor_workload.append({
            'name': mentor.name,
            'domain': mentor.primary_domain,
            'teams_assigned': alloc_count
        })
    
    context = {
        'hod_name': hod_info['name'],
        'username': hod_info['username'],
        'stats': stats,
        'recent_teams': recent_teams,
        'recent_allocations': recent_allocations,
        'domain_stats': json.dumps(domain_stats),
        'mentor_workload': mentor_workload,
    }
    
    return render(request, "accounts/hod_dash.html", context)


# views.py - Complete HOD Dashboard Views (Add these to your existing views.py)

import json
from django.http import JsonResponse, HttpResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST, require_http_methods
from django.db.models import Q, Count, Avg
from django.db import transaction

from .models import (
    Student, Stu_Login, Mentor, Mentor_Login, Coordinator_Login,
    Team, AllocationResult, ApprovedTeam, ModifyRequest,
    ProjectFile, ProjectDocument, ProjectRemarks,
    ZerothReviewRemark, FirstReviewRemark, SecondReviewRemark, ThirdReviewRemark,
    Announcement, AnnouncementStatus, Annotation
)


# =========================
# HOD AUTHENTICATION HELPER
# =========================

def get_hod_session(request):
    """Get HOD info from session - HOD uses HOD_Login table"""
    hod_id = request.session.get("hod_id")
    username = request.session.get("username")
    hod_name = request.session.get("hod_name")  # Stored as mentor_name in session
    
    return {
        'id': hod_id,
        'username': username,
        'name': hod_name
    }


def hod_required(view_func):
    """Decorator to check if HOD is logged in"""
    def wrapper(request, *args, **kwargs):
        hod_info = get_hod_session(request)
        if not hod_info['id']:
            return redirect("login")
        return view_func(request, *args, **kwargs)
    return wrapper


# =========================
# MAIN HOD DASHBOARD
# =========================

@hod_required
def hod_dashboard(request):
    """Complete HOD Dashboard with full system overview"""
    hod_info = get_hod_session(request)
    
    # Dashboard Statistics
    stats = {
        'total_students': Student.objects.count(),
        'total_mentors': Mentor.objects.count(),
        'total_teams': Team.objects.count(),
        'total_coordinators': Coordinator_Login.objects.count(),
        'approved_teams': Team.objects.filter(status='approved').count(),
        'pending_teams': Team.objects.filter(status='pending').count(),
        'pending_update_teams': Team.objects.filter(status='pending_update').count(),
        'total_allocations': AllocationResult.objects.count(),
        'unallocated_teams': Team.objects.exclude(
            project_title__in=AllocationResult.objects.values_list('team_name', flat=True)
        ).count(),
    }
    
    # Recent Activity
    recent_teams = Team.objects.all().order_by('-created_at')[:5]
    recent_allocations = AllocationResult.objects.all().order_by('-allocated_at')[:5]
    recent_announcements = Announcement.objects.all().order_by('-created_at')[:5]
    
    # Domain distribution for chart
    domain_stats = {}
    for team in Team.objects.exclude(domain__isnull=True).exclude(domain=''):
        domain = team.domain.strip().upper()
        domain_stats[domain] = domain_stats.get(domain, 0) + 1
    
    # Mentor workload distribution
    mentor_workload = []
    for mentor in Mentor.objects.all():
        alloc_count = AllocationResult.objects.filter(mentor_name=mentor.name).count()
        mentor_workload.append({
            'name': mentor.name,
            'domain': mentor.primary_domain,
            'teams_assigned': alloc_count
        })
    
    context = {
        'hod_name': hod_info['name'],
        'username': hod_info['username'],
        'stats': stats,
        'recent_teams': recent_teams,
        'recent_allocations': recent_allocations,
        'recent_announcements': recent_announcements,
        'domain_stats': json.dumps(domain_stats),
        'mentor_workload': mentor_workload,
    }
    
    return render(request, "accounts/hod_dash.html", context)


# =========================
# HOD PASSWORD RESET
# =========================

@hod_required
@require_POST
def hod_reset_password(request):
    """HOD password reset"""
    hod_info = get_hod_session(request)
    new_password = request.POST.get("new_password")
    confirm_password = request.POST.get("confirm_password")
    
    if not new_password or not confirm_password:
        return JsonResponse({"status": "error", "message": "Both fields required"})
    
    if new_password != confirm_password:
        return JsonResponse({"status": "error", "message": "Passwords don't match"})
    
    try:
        user = HOD_Login.objects.get(id=hod_info['id'])
        user.password = new_password
        user.save()
        return JsonResponse({"status": "success", "message": "Password updated"})
    except Coordinator_Login.DoesNotExist:
        return JsonResponse({"status": "error", "message": "User not found"})


# =========================
# STUDENT MANAGEMENT (HOD)
# =========================

@hod_required
def hod_students(request):
    """View all students with full management"""
    students = Student.objects.all().order_by('student_id')
    student_data = []
    
    for s in students:
        login = Stu_Login.objects.filter(username=s.student_id).first()
        # Check if student is in a team
        team = None
        for t in Team.objects.all():
            if t.members and s.student_id in t.members.split(','):
                team = t
                break
        
        student_data.append({
            'student': s,
            'login': login,
            'team': team,
            'team_name': team.project_title if team else 'Not Assigned'
        })
    
    return render(request, "hod/hod_students.html", {
        'students_data': student_data,
        'total_count': len(student_data)
    })


@hod_required
@require_POST
def hod_add_student(request):
    """Add new student"""
    try:
        student_id = request.POST.get('student_id', '').strip().upper()
        name = request.POST.get('name', '').strip()
        cgpa = request.POST.get('cgpa', '0')
        clas = request.POST.get('class', '').strip()
        password = request.POST.get('password', 'student123')
        
        if not student_id or not name:
            return JsonResponse({"status": "error", "message": "ID and Name required"})
        
        # Create student
        student, created = Student.objects.update_or_create(
            student_id=student_id,
            defaults={
                'name': name,
                'cgpa': float(cgpa) if cgpa else 0.0,
                'clas': clas or get_class_from_roll(student_id)
            }
        )
        
        # Create login
        Stu_Login.objects.update_or_create(
            username=student_id,
            defaults={'password': password}
        )
        
        return JsonResponse({
            "status": "success", 
            "message": f"Student {'created' if created else 'updated'} successfully",
            "student_id": student_id
        })
        
    except Exception as e:
        return JsonResponse({"status": "error", "message": str(e)})


@hod_required
@require_POST
def hod_delete_student(request, student_id):
    """Delete student and related data"""
    try:
        with transaction.atomic():
            # Remove from teams first
            teams = Team.objects.all()
            for team in teams:
                if team.members and student_id in team.members.split(','):
                    members = team.members.split(',')
                    names = team.member_names.split(',') if team.member_names else []
                    
                    # Find index
                    try:
                        idx = members.index(student_id)
                        members.pop(idx)
                        if idx < len(names):
                            names.pop(idx)
                    except ValueError:
                        pass
                    
                    if len(members) < 3:
                        # Delete team if too few members
                        team.delete()
                    else:
                        team.members = ','.join(members)
                        team.member_names = ','.join(names)
                        team.save()
            
            # Delete login and student
            Stu_Login.objects.filter(username=student_id).delete()
            Student.objects.filter(student_id=student_id).delete()
            
            return JsonResponse({"status": "success", "message": "Student deleted"})
            
    except Exception as e:
        return JsonResponse({"status": "error", "message": str(e)})


# =========================
# MENTOR MANAGEMENT (HOD)
# =========================

@hod_required
def hod_mentors(request):
    """View all mentors with full management"""
    mentors = Mentor.objects.all().order_by('name')
    mentor_data = []
    
    for m in mentors:
        login = Mentor_Login.objects.filter(username=m.username).first()
        alloc_count = AllocationResult.objects.filter(mentor_name=m.name).count()
        teams = AllocationResult.objects.filter(mentor_name=m.name)
        
        mentor_data.append({
            'mentor': m,
            'login': login,
            'teams_count': alloc_count,
            'teams': teams
        })
    
    return render(request, "hod/hod_mentors.html", {
        'mentors_data': mentor_data,
        'total_count': len(mentor_data)
    })


@hod_required
@require_POST
def hod_add_mentor(request):
    """Add new mentor"""
    try:
        username = request.POST.get('username', '').strip()
        name = request.POST.get('name', '').strip()
        primary_domain = request.POST.get('primary_domain', '').strip()
        experience = request.POST.get('experience', '0')
        alt_domains = request.POST.get('alternative_domains', '').strip()
        password = request.POST.get('password', 'mentor123')
        
        if not username or not name:
            return JsonResponse({"status": "error", "message": "Username and Name required"})
        
        # Create mentor profile
        mentor, created = Mentor.objects.update_or_create(
            username=username,
            defaults={
                'name': name,
                'primary_domain': primary_domain,
                'experience': int(experience) if experience else 0,
                'alternative_domains': alt_domains if alt_domains else None
            }
        )
        
        # Create login
        Mentor_Login.objects.update_or_create(
            username=username,
            defaults={
                'name': name,
                'password': password
            }
        )
        
        return JsonResponse({
            "status": "success",
            "message": f"Mentor {'created' if created else 'updated'} successfully"
        })
        
    except Exception as e:
        return JsonResponse({"status": "error", "message": str(e)})


@hod_required
@require_POST
def hod_delete_mentor(request, username):
    """Delete mentor and handle reallocation"""
    try:
        with transaction.atomic():
            mentor = Mentor.objects.filter(username=username).first()
            if mentor:
                # Delete allocations for this mentor
                AllocationResult.objects.filter(mentor_name=mentor.name).delete()
                
                # Delete login and mentor
                Mentor_Login.objects.filter(username=username).delete()
                mentor.delete()
            
            return JsonResponse({"status": "success", "message": "Mentor deleted. Teams are now unallocated."})
            
    except Exception as e:
        return JsonResponse({"status": "error", "message": str(e)})


# =========================
# COORDINATOR MANAGEMENT (HOD)
# =========================

@hod_required
def hod_hods(request):
    """View all HODs"""
    hods = HOD.objects.all().order_by('name')
    hod_data = []
    
    for h in hods:
        login = HOD_Login.objects.filter(username=h.username).first()
        hod_data.append({
            'hod': h,
            'login': login
        })
    
    return render(request, "hod/hod_hods.html", {
        'hods_data': hod_data,
        'total_count': len(hod_data)
    })


@hod_required
@require_POST
def hod_add_hod(request):
    """Add new HOD"""
    try:
        username = request.POST.get('username', '').strip()
        name = request.POST.get('name', '').strip()
        department = request.POST.get('department', 'CSE').strip()
        email = request.POST.get('email', '').strip()
        phone = request.POST.get('phone', '').strip()
        password = request.POST.get('password', 'hod123')
        
        if not username or not name:
            return JsonResponse({"status": "error", "message": "Username and Name required"})
        
        # Create HOD profile
        HOD.objects.update_or_create(
            username=username,
            defaults={
                'name': name,
                'department': department,
                'email': email if email else None,
                'phone': phone if phone else None
            }
        )
        
        # Create login
        HOD_Login.objects.update_or_create(
            username=username,
            defaults={
                'name': name,
                'password': password
            }
        )
        
        return JsonResponse({"status": "success", "message": "HOD added successfully"})
        
    except Exception as e:
        return JsonResponse({"status": "error", "message": str(e)})


@hod_required
@require_POST
def hod_delete_hod(request, username):
    """Delete HOD"""
    try:
        HOD_Login.objects.filter(username=username).delete()
        HOD.objects.filter(username=username).delete()
        return JsonResponse({"status": "success", "message": "HOD deleted"})
    except Exception as e:
        return JsonResponse({"status": "error", "message": str(e)})

# =========================
# TEAM MANAGEMENT (HOD)
# =========================

@hod_required
def hod_teams(request):
    """View all teams with full management"""
    teams = Team.objects.all().order_by('-created_at')
    team_data = []
    
    for t in teams:
        members = []
        if t.members:
            member_ids = t.members.split(',')
            member_names = t.member_names.split(',') if t.member_names else []
            for i, mid in enumerate(member_ids):
                name = member_names[i] if i < len(member_names) else mid
                members.append({'id': mid, 'name': name})
        
        allocation = AllocationResult.objects.filter(team_name=t.project_title).first()
        
        team_data.append({
            'team': t,
            'members': members,
            'member_count': len(members),
            'allocation': allocation,
            'mentor_name': allocation.mentor_name if allocation else 'Not Assigned'
        })
    
    return render(request, "hod/hod_teams.html", {
        'teams_data': team_data,
        'total_count': len(team_data),
        'approved_count': Team.objects.filter(status='approved').count(),
        'pending_count': Team.objects.filter(status='pending').count(),
        'update_count': Team.objects.filter(status='pending_update').count()
    })


@hod_required
@require_POST
def hod_create_team(request):
    """Create team manually"""
    try:
        project_title = request.POST.get('project_title', '').strip()
        domain = request.POST.get('domain', '').strip().upper()
        student_class = request.POST.get('student_class', '').strip()
        members = request.POST.getlist('members[]')
        member_names = request.POST.getlist('member_names[]')
        
        if not project_title or len(members) < 3:
            return JsonResponse({"status": "error", "message": "Title and at least 3 members required"})
        
        team = Team.objects.create(
            project_title=project_title,
            student_class=student_class,
            domain=domain,
            members=','.join(members),
            member_names=','.join(member_names),
            status='approved',  # HOD created teams are auto-approved
            leader_id=members[0] if members else None
        )
        
        return JsonResponse({
            "status": "success",
            "message": "Team created successfully",
            "team_id": team.id
        })
        
    except Exception as e:
        return JsonResponse({"status": "error", "message": str(e)})


@hod_required
@require_POST
def hod_delete_team(request, team_id):
    """Delete team completely"""
    try:
        with transaction.atomic():
            team = get_object_or_404(Team, id=team_id)
            
            # Delete related files
            ProjectFile.objects.filter(team_name=team.project_title).delete()
            ProjectRemarks.objects.filter(team_name=team.project_title).delete()
            
            # Delete remarks
            ZerothReviewRemark.objects.filter(team_name=team.project_title).delete()
            FirstReviewRemark.objects.filter(team_name=team.project_title).delete()
            SecondReviewRemark.objects.filter(team_name=team.project_title).delete()
            ThirdReviewRemark.objects.filter(team_name=team.project_title).delete()
            
            # Delete allocation
            AllocationResult.objects.filter(team_name=team.project_title).delete()
            
            # Delete team
            team.delete()
            
            return JsonResponse({"status": "success", "message": "Team and all related data deleted"})
            
    except Exception as e:
        return JsonResponse({"status": "error", "message": str(e)})


@hod_required
@require_POST
def hod_update_team_status(request, team_id):
    """Update team status"""
    try:
        team = get_object_or_404(Team, id=team_id)
        new_status = request.POST.get('status')
        
        if new_status in ['pending', 'approved', 'pending_update']:
            team.status = new_status
            
            if new_status == 'approved':
                team.needs_update_problem = False
                team.needs_update_domain = False
                team.needs_update_members = False
                team.modification_reason = ''
            
            team.save()
            return JsonResponse({"status": "success", "message": f"Status updated to {new_status}"})
        
        return JsonResponse({"status": "error", "message": "Invalid status"})
        
    except Exception as e:
        return JsonResponse({"status": "error", "message": str(e)})


@hod_required
@require_POST
def hod_edit_team(request, team_id):
    """Edit team details"""
    try:
        team = get_object_or_404(Team, id=team_id)
        
        team.project_title = request.POST.get('project_title', team.project_title)
        team.domain = request.POST.get('domain', team.domain).strip().upper()
        team.student_class = request.POST.get('student_class', team.student_class)
        
        # Update members if provided
        new_members = request.POST.get('members')
        if new_members:
            team.members = new_members
            member_ids = new_members.split(',')
            names = []
            for mid in member_ids:
                stu = Student.objects.filter(student_id=mid.strip()).first()
                names.append(stu.name if stu else mid)
            team.member_names = ','.join(names)
        
        team.save()
        return JsonResponse({"status": "success", "message": "Team updated successfully"})
        
    except Exception as e:
        return JsonResponse({"status": "error", "message": str(e)})


# =========================
# ALLOCATION MANAGEMENT (HOD)
# =========================
# =========================
# HOD ALLOCATION MANAGEMENT
# =========================

@hod_required
def hod_allocations(request):
    """View all allocations with management"""
    allocations = AllocationResult.objects.all().order_by('-allocated_at')
    
    # Teams without allocation
    allocated_team_names = AllocationResult.objects.values_list('team_name', flat=True)
    unallocated_teams = Team.objects.exclude(project_title__in=allocated_team_names)
    
    # Available mentors for manual allocation
    mentors = Mentor.objects.all()
    
    return render(request, "accounts/hod_allocations.html", {
        'allocations': allocations,
        'unallocated_teams': unallocated_teams,
        'mentors': mentors,
        'total_allocations': allocations.count(),
        'unallocated_count': unallocated_teams.count()
    })


@hod_required
@require_POST
def hod_manual_allocate(request):
    """Manually allocate mentor to team"""
    try:
        team_name = request.POST.get('team_name')
        mentor_username = request.POST.get('mentor_username')
        
        team = get_object_or_404(Team, project_title=team_name)
        mentor = get_object_or_404(Mentor, username=mentor_username)
        
        AllocationResult.objects.update_or_create(
            team_name=team_name,
            defaults={
                'team_domain': team.domain or '',
                'mentor_name': mentor.name,
                'mentor_domain': mentor.primary_domain,
                'alt_domains': mentor.alternative_domains or '',
                'experience': 'Expert' if mentor.experience >= 4 else 'Beginner',
                'similarity_score': 100.0,
                'reason': 'Manually assigned by HOD'
            }
        )
        
        return JsonResponse({"status": "success", "message": "Allocation created successfully"})
        
    except Exception as e:
        return JsonResponse({"status": "error", "message": str(e)})


@hod_required
@require_POST
def hod_delete_allocation(request, allocation_id):
    """Delete allocation"""
    try:
        alloc = get_object_or_404(AllocationResult, id=allocation_id)
        alloc.delete()
        return JsonResponse({"status": "success", "message": "Allocation removed"})
    except Exception as e:
        return JsonResponse({"status": "error", "message": str(e)})


@hod_required
@require_POST
def hod_reallocate_team(request):
    """Reallocate team to different mentor"""
    try:
        team_name = request.POST.get('team_name')
        new_mentor_username = request.POST.get('new_mentor_username')
        
        mentor = get_object_or_404(Mentor, username=new_mentor_username)
        alloc = get_object_or_404(AllocationResult, team_name=team_name)
        
        alloc.mentor_name = mentor.name
        alloc.mentor_domain = mentor.primary_domain
        alloc.alt_domains = mentor.alternative_domains or ''
        alloc.experience = 'Expert' if mentor.experience >= 4 else 'Beginner'
        alloc.reason = 'Reassigned by HOD'
        alloc.save()
        
        return JsonResponse({"status": "success", "message": "Team reallocated successfully"})
        
    except Exception as e:
        return JsonResponse({"status": "error", "message": str(e)})
# =========================
# REVIEW MANAGEMENT (HOD)
# =========================
# =========================
# HOD ML ALLOCATION (HOD Style)
# =========================

@hod_required
def hod_run_allocation(request):
    """
    HOD ML Allocation page - same features as coordinator but with HOD styling.
    HOD can run allocation, view results, edit manually, and save.
    """
    # ---------------------
    # Fetch teams from DB
    # ---------------------
    teams_qs = Team.objects.all()
    teams = [{"id": t.id, "name": t.project_title, "domain": t.domain} for t in teams_qs]
    print("✅ Teams fetched from DB:", teams)

    if not teams:
        return render(request, "hod/hod_allocation.html", {
            "allocations": [],
            "teams_data": [],
            "mentors_data": [],
            "avg_similarity": 0,
            "error": "No teams available."
        })

    # ---------------------
    # Fetch mentors from DB
    # ---------------------
    mentors_qs = Mentor.objects.all()
    mentors = []
    mentors_data = []  # For JS autocomplete in template
    
    for m in mentors_qs:
        alt_list = [d.strip() for d in m.alternative_domains.split(",")] if m.alternative_domains else []
        
        mentors.append({
            "id": m.id,
            "domain": m.primary_domain,
            "name": m.name,
            "experience": "Expert" if m.experience >= 4 else "Beginner",
            "alt_domains": alt_list
        })
        
        mentors_data.append({
            "id": m.id,
            "name": m.name,
            "domain": m.primary_domain,
            "alt_domains": json.dumps(alt_list)
        })
    
    print("✅ Mentors fetched from DB:", mentors)

    if not mentors:
        # Teams remain available for manual setup even before mentor records are uploaded.
        teams_data = [{
            "id": t.id, "name": t.project_title, "domain": t.domain,
            "member_names": t.member_names or "", "members": t.members or "",
            "leader_id": t.leader_id or "",
        } for t in teams_qs]
        return render(request, "hod/hod_allocation.html", {
            "allocations": [], "teams_data": teams_data, "mentors_data": [],
            "avg_similarity": 0, "error": "No mentors available. Upload the mentor/guide roster to begin allocation."
        })

    # ---------------------
    # ML Allocation
    # ---------------------
    allocations_df = allocate_mentors_ml(teams, mentors)
    print("✅ Allocations DataFrame:\n", allocations_df)

    # ---------------------
    # Rename columns for template & DB
    # ---------------------
    allocations_df.rename(columns={
        "Team": "team_name",
        "Team Domain": "team_domain",
        "Mentor": "mentor_name",
        "Mentor Domain": "mentor_domain",
        "Mentor Alt Domains": "alt_domains",
        "Experience": "experience",
        "Similarity Score": "similarity_score",
        "Reason": "reason"
    }, inplace=True)

    # Convert alt_domains to comma-separated strings
    allocations_df["alt_domains"] = allocations_df["alt_domains"].fillna("").apply(
        lambda x: x if isinstance(x, str) else ", ".join(x)
    )

    # Calculate average similarity
    avg_similarity = round(allocations_df["similarity_score"].mean(), 1) if not allocations_df.empty else 0

    # ---------------------
    # Save allocations to DB
    # ---------------------
    for _, row in allocations_df.iterrows():
        AllocationResult.objects.update_or_create(
            team_name=row["team_name"],
            defaults={
                "team_domain": row["team_domain"],
                "mentor_name": row["mentor_name"],
                "mentor_domain": row["mentor_domain"],
                "alt_domains": row["alt_domains"],
                "experience": row["experience"],
                "similarity_score": row["similarity_score"],
                "reason": row["reason"]
            }
        )

    # ---------------------
    # Prepare template data
    # ---------------------
    allocations = allocations_df.to_dict(orient="records")
    print("✅ Allocations list for template:", allocations)

    # Teams data for JS autocomplete
    teams_data = [{
        "id": t.id,
        "name": t.project_title,
        "domain": t.domain
    } for t in teams_qs]

    return render(request, "hod/hod_allocation.html", {
        "allocations": allocations,
        "teams_data": teams_data,
        "mentors_data": mentors_data,
        "avg_similarity": avg_similarity,
    })


@hod_required
@csrf_exempt
def hod_save_allocations(request):
    """
    Save manually edited allocations from HOD allocation page
    """
    if request.method != "POST":
        return JsonResponse({"status": "fail", "message": "POST required"}, status=400)

    try:
        data = json.loads(request.body)
        allocations = data.get("allocations", [])
        
        print(f"💾 HOD saving {len(allocations)} allocations...")

        for idx, alloc in enumerate(allocations):
            team_name = alloc.get("teamName", "").strip()
            if not team_name:
                continue
                
            AllocationResult.objects.update_or_create(
                team_name=team_name,
                defaults={
                    "team_domain": alloc.get("teamDomain", ""),
                    "mentor_name": alloc.get("mentorName", ""),
                    "mentor_domain": alloc.get("mentorDomain", ""),
                    "experience": "Unknown",
                    "similarity_score": 0,
                    "reason": "Manually assigned by HOD",
                    "alt_domains": ""
                }
            )

        return JsonResponse({
            "status": "success",
            "saved": len(allocations),
            "message": f"{len(allocations)} allocations saved successfully"
        })

    except Exception as e:
        print("❌ HOD save error:", e)
        import traceback
        traceback.print_exc()
        return JsonResponse({
            "status": "fail",
            "message": str(e)
        }, status=500)
    
@hod_required
def hod_reviews(request):
    """View all review data across all teams"""
    
    # Get all teams with their review status
    teams = Team.objects.all().order_by('project_title')
    review_data = []
    
    for team in teams:
        allocation = AllocationResult.objects.filter(team_name=team.project_title).first()
        mentor_name = allocation.mentor_name if allocation else None
        
        # Check files for each review stage
        files = {
            'zeroth': {
                'abstract': ProjectFile.objects.filter(team_name=team.project_title, review_type='zero', file_type='abstract').first(),
                'pdf': ProjectFile.objects.filter(team_name=team.project_title, review_type='zero', file_type='pdf').first(),
                'ppt': ProjectFile.objects.filter(team_name=team.project_title, review_type='zero', file_type='ppt').first(),
            },
            'first': {
                'ppt': ProjectFile.objects.filter(team_name=team.project_title, review_type='one', file_type='ppt').first(),
            },
            'second': {
                'ppt': ProjectFile.objects.filter(team_name=team.project_title, review_type='two', file_type='ppt').first(),
            },
            'third': {
                'ppt': ProjectFile.objects.filter(team_name=team.project_title, review_type='three', file_type='ppt').first(),
            }
        }
        
        # Get remarks count
        remarks_count = {
            'zeroth': ZerothReviewRemark.objects.filter(team_name=team.project_title).count(),
            'first': FirstReviewRemark.objects.filter(team_name=team.project_title).count(),
            'second': SecondReviewRemark.objects.filter(team_name=team.project_title).count(),
            'third': ThirdReviewRemark.objects.filter(team_name=team.project_title).count(),
        }
        
        review_data.append({
            'team': team,
            'mentor_name': mentor_name,
            'files': files,
            'remarks_count': remarks_count,
            'allocation': allocation
        })
    
    return render(request, "hod/hod_reviews.html", {
        'review_data': review_data,
        'total_teams': len(review_data)
    })


@hod_required
def hod_view_team_remarks(request, team_name, review_stage):
    """View specific team remarks for a review stage"""
    team = get_object_or_404(Team, project_title=team_name)
    
    if review_stage == 'zeroth':
        remarks = ZerothReviewRemark.objects.filter(team_name=team_name).order_by('created_at')
    elif review_stage == 'first':
        remarks = FirstReviewRemark.objects.filter(team_name=team_name).order_by('created_at')
    elif review_stage == 'second':
        remarks = SecondReviewRemark.objects.filter(team_name=team_name).order_by('created_at')
    elif review_stage == 'third':
        remarks = ThirdReviewRemark.objects.filter(team_name=team_name).order_by('created_at')
    else:
        remarks = []
    
    return render(request, "hod/hod_team_remarks.html", {
        'team': team,
        'review_stage': review_stage,
        'remarks': remarks
    })


# =========================
# ANNOUNCEMENT MANAGEMENT (HOD)
# =========================

@hod_required
def hod_announcements(request):
    """Manage all announcements"""
    announcements = Announcement.objects.all().order_by('-created_at')
    
    # Stats
    stats = {
        'total': announcements.count(),
        'deadline': announcements.filter(ann_type='deadline').count(),
        'schedule': announcements.filter(ann_type='schedule').count(),
        'instruction': announcements.filter(ann_type='instruction').count(),
    }
    
    return render(request, "hod/hod_announcements.html", {
        'announcements': announcements,
        'stats': stats
    })


@hod_required
@require_POST
def hod_create_announcement(request):
    """Create announcement as HOD"""
    try:
        hod_info = get_hod_session(request)
        title = request.POST.get('title')
        ann_type = request.POST.get('ann_type')
        target = request.POST.get('target')
        message = request.POST.get('message', '')
        
        if not title or not ann_type or not target:
            return JsonResponse({"status": "error", "message": "Required fields missing"})
        
        announcement = Announcement.objects.create(
            title=title,
            ann_type=ann_type,
            target_role=target,
            message=message,
            created_by_username=hod_info['username'],
            created_by_name=hod_info['name']
        )
        
        # Create status records
        status_objects = []
        if target in ['student', 'both']:
            for s in Student.objects.all():
                status_objects.append(AnnouncementStatus(
                    announcement=announcement,
                    receiver_role='student',
                    receiver_id=s.student_id,
                    receiver_name=s.name
                ))
        
        if target in ['mentor', 'both']:
            for m in Mentor_Login.objects.all():
                status_objects.append(AnnouncementStatus(
                    announcement=announcement,
                    receiver_role='mentor',
                    receiver_id=m.username,
                    receiver_name=m.name
                ))
        
        AnnouncementStatus.objects.bulk_create(status_objects)
        
        return JsonResponse({"status": "success", "message": "Announcement sent to all"})
        
    except Exception as e:
        return JsonResponse({"status": "error", "message": str(e)})


@hod_required
@require_POST
def hod_delete_announcement(request, ann_id):
    """Delete announcement"""
    try:
        Announcement.objects.filter(id=ann_id).delete()
        return JsonResponse({"status": "success", "message": "Announcement deleted"})
    except Exception as e:
        return JsonResponse({"status": "error", "message": str(e)})


# =========================
# REPORTS & ANALYTICS (HOD)
# =========================

@hod_required
def hod_reports(request):
    """Generate system reports"""
    
    # Class-wise team distribution
    class_distribution = {}
    for team in Team.objects.all():
        cls = team.student_class or 'Unknown'
        class_distribution[cls] = class_distribution.get(cls, 0) + 1
    
    # Domain-wise distribution
    domain_distribution = {}
    for team in Team.objects.exclude(domain__isnull=True).exclude(domain=''):
        dom = team.domain.strip().upper()
        domain_distribution[dom] = domain_distribution.get(dom, 0) + 1
    
    # Mentor allocation stats
    mentor_stats = []
    for mentor in Mentor.objects.all():
        allocs = AllocationResult.objects.filter(mentor_name=mentor.name)
        mentor_stats.append({
            'name': mentor.name,
            'domain': mentor.primary_domain,
            'experience': mentor.experience,
            'teams_count': allocs.count(),
            'avg_similarity': round(allocs.aggregate(Avg('similarity_score'))['similarity_score__avg'] or 0, 2)
        })
    
    # Review completion stats
    review_stats = []
    for team in Team.objects.all():
        zeroth_files = ProjectFile.objects.filter(team_name=team.project_title, review_type='zero').count()
        first_files = ProjectFile.objects.filter(team_name=team.project_title, review_type='one').count()
        second_files = ProjectFile.objects.filter(team_name=team.project_title, review_type='two').count()
        third_files = ProjectFile.objects.filter(team_name=team.project_title, review_type='three').count()
        
        review_stats.append({
            'team_name': team.project_title,
            'zeroth': zeroth_files > 0,
            'first': first_files > 0,
            'second': second_files > 0,
            'third': third_files > 0,
            'status': team.status
        })
    
    context = {
        'class_distribution': json.dumps(class_distribution),
        'domain_distribution': json.dumps(domain_distribution),
        'mentor_stats': mentor_stats,
        'review_stats': review_stats,
        'total_students': Student.objects.count(),
        'total_teams': Team.objects.count(),
        'total_mentors': Mentor.objects.count(),
    }
    
    return render(request, "hod/hod_reports.html", context)


# =========================
# DATABASE CLEANUP (HOD)
# =========================

@hod_required
@require_POST
def hod_clear_all_data(request):
    """⚠️ DANGER: Clear all system data"""
    try:
        password = request.POST.get('confirm_password')
        hod_info = get_hod_session(request)
        
        # Verify HOD password
        hod = Coordinator_Login.objects.filter(id=hod_info['id']).first()
        if not hod or hod.password != password:
            return JsonResponse({"status": "error", "message": "Invalid password"})
        
        with transaction.atomic():
            # Delete in order to avoid FK constraints
            Annotation.objects.all().delete()
            ProjectRemarks.objects.all().delete()
            ProjectFile.objects.all().delete()
            ProjectDocument.objects.all().delete()
            ZerothReviewRemark.objects.all().delete()
            FirstReviewRemark.objects.all().delete()
            SecondReviewRemark.objects.all().delete()
            ThirdReviewRemark.objects.all().delete()
            AnnouncementStatus.objects.all().delete()
            Announcement.objects.all().delete()
            AllocationResult.objects.all().delete()
            ApprovedTeam.objects.all().delete()
            ModifyRequest.objects.all().delete()
            Team.objects.all().delete()
            Student.objects.all().delete()
            Stu_Login.objects.all().delete()
            Mentor.objects.all().delete()
            Mentor_Login.objects.all().delete()
            Coordinator_Login.objects.all().delete()
            HOD_Login.objects.exclude(id=hod_info['id']).delete()
            HOD.objects.exclude(username=hod_info['username']).delete()
            
            return JsonResponse({
                "status": "success",
                "message": "All data cleared. Only your HOD account remains."
            })
            
    except Exception as e:
        return JsonResponse({"status": "error", "message": str(e)})


# =========================
# SEARCH API (HOD)
# =========================

@hod_required
def hod_search(request):
    """Global search across all entities"""
    query = request.GET.get('q', '').strip()
    
    if not query:
        return JsonResponse({"results": []})
    
    results = []
    
    # Search students
    students = Student.objects.filter(
        Q(student_id__icontains=query) | Q(name__icontains=query)
    )[:5]
    for s in students:
        results.append({
            'type': 'student',
            'id': s.student_id,
            'name': s.name,
            'url': f'/hod/students/'
        })
    
    # Search mentors
    mentors = Mentor.objects.filter(
        Q(name__icontains=query) | Q(username__icontains=query) | Q(primary_domain__icontains=query)
    )[:5]
    for m in mentors:
        results.append({
            'type': 'mentor',
            'id': m.username,
            'name': m.name,
            'url': f'/hod/mentors/'
        })
    
    # Search teams
    teams = Team.objects.filter(
        Q(project_title__icontains=query) | Q(domain__icontains=query)
    )[:5]
    for t in teams:
        results.append({
            'type': 'team',
            'id': t.id,
            'name': t.project_title,
            'url': f'/hod/teams/'
        })
    
    return JsonResponse({"results": results, "query": query})


import csv
import io
import pandas as pd
from django.http import HttpResponse
from .models import (
    Student, Stu_Login, 
    Mentor, Mentor_Login, 
    Coordinator_Login,
    Announcement, AnnouncementStatus
)


# =========================
# HELPER: Fetch all data for template
# =========================

def get_all_data():
    """Fetch coordinator dashboard data with bulk login lookups (no N+1 queries)."""

    # Load login credentials once per account type. The previous implementation
    # issued one SQL query per student/mentor/HOD, which caused dashboard
    # requests to time out on larger TiDB datasets.
    student_logins = dict(
        Stu_Login.objects.values_list("username", "password")
    )
    students_data = [
        {
            "student_id": s.student_id,
            "name": s.name,
            "cgpa": s.cgpa,
            "clas": s.clas,
            "username": s.student_id,
            "password": student_logins.get(s.student_id, "—"),
        }
        for s in Student.objects.all().iterator(chunk_size=1000)
    ]

    mentor_logins = dict(
        Mentor_Login.objects.values_list("username", "password")
    )
    mentors_data = [
        {
            "username": m.username,
            "name": m.name,
            "primary_domain": m.primary_domain,
            "experience": m.experience,
            "alternative_domains": m.alternative_domains or "-",
            "password": mentor_logins.get(m.username, "—"),
        }
        for m in Mentor.objects.all().iterator(chunk_size=500)
    ]

    coordinators_data = [
        {
            "username": item.username,
            "name": item.name,
            "password": item.password,
        }
        for item in Coordinator_Login.objects.all().iterator(chunk_size=500)
    ]

    hod_logins = dict(
        HOD_Login.objects.values_list("username", "password")
    )
    hods_data = [
        {
            "username": h.username,
            "name": h.name,
            "department": h.department,
            "password": hod_logins.get(h.username, "—"),
        }
        for h in HOD.objects.all().iterator(chunk_size=500)
    ]

    return {
        "students_data": students_data,
        "student_count": len(students_data),
        "mentors_data": mentors_data,
        "mentor_count": len(mentors_data),
        "coordinators_data": coordinators_data,
        "coordinator_count": len(coordinators_data),
        "hods_data": hods_data,
        "hod_count": len(hods_data),
    }


# =========================
# CSV TEMPLATE DOWNLOAD
# =========================

def download_csv_template(request, template_type):
    """Download empty CSV template with correct headers"""
    
    if template_type == 'student':
        headers = ['student_id', 'name', 'cgpa', 'clas', 'username', 'password']
        filename = 'student_template.csv'
    elif template_type == 'mentor':
        headers = ['username', 'name', 'primary_domain', 'experience', 'alternative_domains', 'password']
        filename = 'mentor_template.csv'
    elif template_type == 'hod':
        headers = ['username', 'name', 'password']
        filename = 'hod_template.csv'
    else:
        return HttpResponse("Invalid template type", status=400)
    
    response = HttpResponse(content_type='text/csv')
    response['Content-Disposition'] = f'attachment; filename="{filename}"'
    
    writer = csv.writer(response)
    writer.writerow(headers)
    
    return response


# =========================
# STUDENT CSV UPLOAD
# =========================

REQUIRED_STUDENT_COLUMNS = {"student_id", "name", "cgpa", "clas", "username", "password"}

def upload_student_csv(request):
    allowed = []
    not_allowed = []
    
    # Start with all existing data
    context = get_all_data()
    context['active_tab'] = 'student_csv'
    context['student_uploaded'] = 0

    if request.method == 'POST':
        file = request.FILES.get('file')

        if not file:
            context['error'] = 'No file uploaded'
            return render(request, 'coordinator/coord_dash.html', context)

        if file.name.endswith(('.xlsx', '.xls')):
            context['error'] = 'Excel files are not supported. Please upload a CSV file.'
            return render(request, 'coordinator/coord_dash.html', context)

        if not file.name.endswith('.csv'):
            context['error'] = 'Invalid file type. Only CSV files are allowed.'
            return render(request, 'coordinator/coord_dash.html', context)

        try:
            df = pd.read_csv(file)
        except Exception:
            context['error'] = 'Unable to read CSV file. Please check the format.'
            return render(request, 'coordinator/coord_dash.html', context)

        if df.empty:
            context['error'] = 'CSV file is empty.'
            return render(request, 'coordinator/coord_dash.html', context)

        # Normalize column names
        df.columns = df.columns.str.strip().str.lower()

        # Validate required columns
        missing_columns = REQUIRED_STUDENT_COLUMNS - set(df.columns)
        if missing_columns:
            context['error'] = f'Missing required columns: {", ".join(missing_columns)}. Please download the template.'
            return render(request, 'coordinator/coord_dash.html', context)

        # Validate structure
        validation_errors = []
        for idx, row in df.iterrows():
            row_num = idx + 2
            
            for col in REQUIRED_STUDENT_COLUMNS:
                if pd.isna(row.get(col)) or str(row.get(col)).strip() == '':
                    validation_errors.append(f"Row {row_num}: Missing '{col}'")
            
            try:
                cgpa = float(row.get('cgpa', 0))
                if cgpa < 0 or cgpa > 10:
                    validation_errors.append(f"Row {row_num}: CGPA must be between 0 and 10")
            except (ValueError, TypeError):
                validation_errors.append(f"Row {row_num}: Invalid CGPA value")

        if validation_errors:
            context['error'] = f"Validation failed ({len(validation_errors)} errors):<br>" + "<br>".join(validation_errors[:5])
            if len(validation_errors) > 5:
                context['error'] += f"<br>... and {len(validation_errors) - 5} more errors"
            return render(request, 'coordinator/coord_dash.html', context)

        # Process rows
        for _, row in df.iterrows():
            try:
                student_id = str(row['student_id']).strip()
                name = str(row['name']).strip()
                cgpa = float(row['cgpa'])
                clas = str(row['clas']).strip()
                username = str(row['username']).strip()
                password = str(row['password']).strip()

                # Create/Update Student
                Student.objects.update_or_create(
                    student_id=student_id,
                    defaults={
                        'name': name,
                        'cgpa': cgpa,
                        'clas': clas
                    }
                )

                # Create/Update Student Login
                Stu_Login.objects.update_or_create(
                    username=username,
                    defaults={
                        'password': password
                    }
                )

                allowed.append({
                    'student_id': student_id,
                    'name': name,
                    'cgpa': cgpa,
                    'clas': clas,
                    'username': username
                })

            except Exception as e:
                not_allowed.append({
                    'student_id': str(row.get('student_id', '')),
                    'name': str(row.get('name', '')),
                    'reason': str(e)
                })

        # Refresh ALL data after upload
        context = get_all_data()
        context.update({
            'active_tab': 'student_csv',
            'student_uploaded': len(allowed),
            'allowed': allowed,
            'not_allowed': not_allowed,
            'show_student_results': True,
            'success_msg': f'Successfully imported {len(allowed)} students!'
        })

        return render(request, 'coordinator/coord_dash.html', context)

    # GET request - just show existing data
    return render(request, 'coordinator/coord_dash.html', context)


# =========================
# MENTOR CSV UPLOAD
# =========================

REQUIRED_MENTOR_COLUMNS = {"username", "name", "primary_domain", "experience", "password"}

def upload_mentor_csv(request):
    allowed = []
    not_allowed = []
    
    # Start with all existing data
    context = get_all_data()
    context['active_tab'] = 'mentor_csv'
    context['mentor_uploaded'] = 0

    if request.method == 'POST':
        file = request.FILES.get('file')

        if not file:
            context['error'] = 'No file uploaded'
            return render(request, 'coordinator/coord_dash.html', context)

        if file.name.endswith(('.xlsx', '.xls')):
            context['error'] = 'Excel files are not supported. Please upload a CSV file.'
            return render(request, 'coordinator/coord_dash.html', context)

        if not file.name.endswith('.csv'):
            context['error'] = 'Invalid file type. Only CSV files are allowed.'
            return render(request, 'coordinator/coord_dash.html', context)

        try:
            df = pd.read_csv(file)
        except Exception:
            context['error'] = 'Unable to read CSV file. Please check the format.'
            return render(request, 'coordinator/coord_dash.html', context)

        if df.empty:
            context['error'] = 'CSV file is empty.'
            return render(request, 'coordinator/coord_dash.html', context)

        # Normalize column names
        df.columns = df.columns.str.strip().str.lower()

        # Validate required columns
        missing_columns = REQUIRED_MENTOR_COLUMNS - set(df.columns)
        if missing_columns:
            context['error'] = f'Missing required columns: {", ".join(missing_columns)}. Please download the template.'
            return render(request, 'coordinator/coord_dash.html', context)

        # Validate structure
        validation_errors = []
        for idx, row in df.iterrows():
            row_num = idx + 2
            
            for col in REQUIRED_MENTOR_COLUMNS:
                if pd.isna(row.get(col)) or str(row.get(col)).strip() == '':
                    validation_errors.append(f"Row {row_num}: Missing '{col}'")
            
            try:
                exp = int(row.get('experience', 0))
                if exp < 0:
                    validation_errors.append(f"Row {row_num}: Experience cannot be negative")
            except (ValueError, TypeError):
                validation_errors.append(f"Row {row_num}: Invalid experience value")

        if validation_errors:
            context['error'] = f"Validation failed ({len(validation_errors)} errors):<br>" + "<br>".join(validation_errors[:5])
            if len(validation_errors) > 5:
                context['error'] += f"<br>... and {len(validation_errors) - 5} more errors"
            return render(request, 'coordinator/coord_dash.html', context)

        # Process rows
        for _, row in df.iterrows():
            try:
                username = str(row['username']).strip()
                name = str(row['name']).strip()
                primary_domain = str(row['primary_domain']).strip()
                experience = int(row['experience'])
                password = str(row['password']).strip()
                alternative_domains = str(row.get('alternative_domains', '')).strip()

                # Create/Update Mentor
                Mentor.objects.update_or_create(
                    username=username,
                    defaults={
                        'name': name,
                        'primary_domain': primary_domain,
                        'experience': experience,
                        'alternative_domains': alternative_domains if alternative_domains else None
                    }
                )

                # Create/Update Mentor Login
                Mentor_Login.objects.update_or_create(
                    username=username,
                    defaults={
                        'name': name,
                        'password': password
                    }
                )

                allowed.append({
                    'username': username,
                    'name': name,
                    'primary_domain': primary_domain,
                    'experience': experience
                })

            except Exception as e:
                not_allowed.append({
                    'username': str(row.get('username', '')),
                    'name': str(row.get('name', '')),
                    'reason': str(e)
                })

        # Refresh ALL data after upload
        context = get_all_data()
        context.update({
            'active_tab': 'mentor_csv',
            'mentor_uploaded': len(allowed),
            'allowed': allowed,
            'not_allowed': not_allowed,
            'show_mentor_results': True,
            'success_msg': f'Successfully imported {len(allowed)} mentors!'
        })

        return render(request, 'coordinator/coord_dash.html', context)

    # GET request - just show existing data
    return render(request, 'coordinator/coord_dash.html', context)


# =========================
# HOD CSV UPLOAD
# =========================

# =========================
# HOD CSV UPLOAD
# =========================

REQUIRED_HOD_COLUMNS = {"username", "name", "password"}

def upload_hod_csv(request):
    allowed = []
    not_allowed = []
    
    context = get_all_data()
    context['active_tab'] = 'hod_csv'
    context['hod_uploaded'] = 0

    if request.method == 'POST':
        file = request.FILES.get('file')

        if not file:
            context['error'] = 'No file uploaded'
            return render(request, 'coordinator/coord_dash.html', context)

        if not file.name.endswith('.csv'):
            context['error'] = 'Invalid file type. Only CSV files allowed.'
            return render(request, 'coordinator/coord_dash.html', context)

        try:
            df = pd.read_csv(file)
        except Exception:
            context['error'] = 'Unable to read CSV file.'
            return render(request, 'coordinator/coord_dash.html', context)

        if df.empty:
            context['error'] = 'CSV file is empty.'
            return render(request, 'coordinator/coord_dash.html', context)

        df.columns = df.columns.str.strip().str.lower()

        missing_columns = REQUIRED_HOD_COLUMNS - set(df.columns)
        if missing_columns:
            context['error'] = f'Missing columns: {", ".join(missing_columns)}'
            return render(request, 'coordinator/coord_dash.html', context)

        for _, row in df.iterrows():
            try:
                username = str(row['username']).strip()
                name = str(row['name']).strip()
                password = str(row['password']).strip()
                department = str(row.get('department', 'CSE')).strip()
                email = str(row.get('email', '')).strip()
                phone = str(row.get('phone', '')).strip()

                HOD.objects.update_or_create(
                    username=username,
                    defaults={
                        'name': name,
                        'department': department,
                        'email': email if email else None,
                        'phone': phone if phone else None
                    }
                )

                HOD_Login.objects.update_or_create(
                    username=username,
                    defaults={
                        'name': name,
                        'password': password
                    }
                )

                allowed.append({'username': username, 'name': name})

            except Exception as e:
                not_allowed.append({
                    'username': str(row.get('username', '')),
                    'name': str(row.get('name', '')),
                    'reason': str(e)
                })

        context = get_all_data()
        context.update({
            'active_tab': 'hod_csv',
            'hod_uploaded': len(allowed),
            'allowed': allowed,
            'not_allowed': not_allowed,
            'show_hod_results': True,
            'success_msg': f'Successfully imported {len(allowed)} HODs!'
        })

        return render(request, 'coordinator/coord_dash.html', context)

    return render(request, 'coordinator/coord_dash.html', context)

# =========================
# SHARED ANNOUNCEMENT DELIVERY
# =========================

def build_announcement_statuses(announcement, target):
    """Create per-recipient inbox rows for the selected audience."""
    statuses = []
    include_students = target in ("student", "both", "all")
    include_mentors = target in ("mentor", "both", "all")
    include_hods = target in ("hod", "all")

    if include_students:
        statuses.extend(
            AnnouncementStatus(
                announcement=announcement,
                receiver_role="student",
                receiver_id=student.student_id,
                receiver_name=student.name,
            )
            for student in Student.objects.only("student_id", "name").iterator()
        )

    if include_mentors:
        statuses.extend(
            AnnouncementStatus(
                announcement=announcement,
                receiver_role="mentor",
                receiver_id=mentor.username,
                receiver_name=mentor.name,
            )
            for mentor in Mentor_Login.objects.only("username", "name").iterator()
        )

    if include_hods:
        statuses.extend(
            AnnouncementStatus(
                announcement=announcement,
                receiver_role="hod",
                receiver_id=hod.username,
                receiver_name=hod.name,
            )
            for hod in HOD_Login.objects.only("username", "name").iterator()
        )

    if statuses:
        AnnouncementStatus.objects.bulk_create(statuses, batch_size=500)
    return len(statuses)


# =========================
# ANNOUNCEMENT-DRIVEN REVIEW STATUS
# =========================

def build_announcement_review_status(announcement):
    """Build team submission status using the review scope saved on a deadline."""
    stage_slug = (announcement.review_stage or "").strip().lower()
    stage = ReviewStage.objects.filter(slug=stage_slug).first()
    if not stage:
        return {"announcement": announcement, "teams": [], "total": 0, "submitted": 0, "pending": 0}

    slug_text = stage_slug.replace("_", "-")
    aliases = [stage_slug, slug_text]
    if "zero" in slug_text:
        aliases += ["zero", "zeroth"]
    elif "first" in slug_text:
        aliases += ["one", "first"]
    elif "second" in slug_text:
        aliases += ["two", "second"]
    elif "third" in slug_text:
        aliases += ["three", "third"]

    if announcement.review_document_key:
        requirements = [{
            "key": announcement.review_document_key,
            "name": announcement.review_document_name or announcement.review_document_key,
        }]
    else:
        requirements = list(
            stage.document_requirements.filter(is_active=True, is_required=True)
            .values("key", "name")
        )

    teams = []
    for team in Team.objects.only("project_title").order_by("project_title").iterator():
        if not team.project_title:
            continue
        checks = []
        for requirement in requirements:
            key = requirement["key"]
            uploaded = ProjectFile.objects.filter(
                team_name=team.project_title,
                review_type__in=aliases,
                file_type__iexact=key,
            ).exists()
            if not uploaded:
                uploaded = ProjectDocument.objects.filter(
                    team_name=team.project_title,
                    review_stage__in=aliases,
                    doc_type__iexact=key,
                ).exists()
            checks.append({
                "name": requirement["name"],
                "submitted": uploaded,
            })
        is_submitted = bool(checks) and all(item["submitted"] for item in checks)
        teams.append({
            "team_name": team.project_title,
            "checks": checks,
            "submitted": is_submitted,
            "status_label": "Submitted" if is_submitted else (
                "Not submitted" if checks else "No required documents configured"
            ),
        })

    return {
        "announcement": announcement,
        "teams": teams,
        "total": len(teams),
        "submitted": sum(1 for team in teams if team["submitted"]),
        "pending": sum(1 for team in teams if not team["submitted"]),
    }


# =========================
# COORDINATOR DASHBOARD
# =========================

def coordinator_dashboard(request):
    coordinator_id = request.session.get("coordinator_id")
    if not coordinator_id:
        return redirect("login")

    coordinator = get_object_or_404(Coordinator_Login, id=coordinator_id)

    # Review configuration: preserve all historical uploads and annotations.
    if request.method == "POST" and request.POST.get("action") == "save_review_stage":
        stage_name = request.POST.get("stage_name", "").strip()
        stage_slug = request.POST.get("stage_slug", "").strip()
        if not stage_name or not stage_slug:
            messages.error(request, "Review stage name and key are required.")
        else:
            stage, created = ReviewStage.objects.get_or_create(
                slug=stage_slug,
                defaults={"name": stage_name, "order": (ReviewStage.objects.count() + 1) * 10},
            )
            if not created:
                stage.name = stage_name
                stage.save(update_fields=["name", "updated_at"])
            messages.success(request, f"Review stage '{stage.name}' saved.")
        return redirect("/coordinator/dashboard/#reviews")

    if request.method == "POST" and request.POST.get("action") == "save_review_document":
        stage = get_object_or_404(ReviewStage, pk=request.POST.get("stage_id"))
        document_name = request.POST.get("document_name", "").strip()
        document_key = request.POST.get("document_key", "").strip()
        if not document_name or not document_key:
            messages.error(request, "Document name and key are required.")
        else:
            ReviewDocumentRequirement.objects.update_or_create(
                stage=stage, key=document_key,
                defaults={
                    "name": document_name,
                    "is_required": request.POST.get("is_required") == "on",
                    "allowed_extensions": request.POST.get("allowed_extensions", "pdf,ppt,pptx,doc,docx").strip() or "pdf,ppt,pptx,doc,docx",
                    "is_active": True,
                },
            )
            messages.success(request, f"'{document_name}' saved under {stage.name}.")
        return redirect("/coordinator/dashboard/#reviews")

    if request.method == "POST" and request.POST.get("action") == "toggle_review_document":
        requirement = get_object_or_404(ReviewDocumentRequirement, pk=request.POST.get("requirement_id"))
        requirement.is_active = not requirement.is_active
        requirement.save(update_fields=["is_active"])
        messages.success(request, f"'{requirement.name}' visibility updated.")
        return redirect("/coordinator/dashboard/#reviews")


    if request.method == "POST" and request.POST.get("action") == "delete_review_document":
        requirement = get_object_or_404(ReviewDocumentRequirement, pk=request.POST.get("requirement_id"))
        document_name = requirement.name
        requirement.delete()
        messages.success(request, f"Review document requirement '{document_name}' deleted. Existing uploaded files are not deleted.")
        return redirect("/coordinator/dashboard/#reviews")

    # Password reset handler
    password_updated = False
    password_error = None

    if request.method == "POST" and request.POST.get("action") == "reset_password":
        new_password = request.POST.get("new_password")
        confirm_password = request.POST.get("confirm_password")

        if not new_password or not confirm_password:
            password_error = "Both fields are required."
        elif new_password != confirm_password:
            password_error = "Passwords do not match."
        else:
            try:
                user = Coordinator_Login.objects.get(username=coordinator.username)
                user.password = new_password
                user.save()
                password_updated = True
            except Coordinator_Login.DoesNotExist:
                password_error = "User not found."

    # Create announcement
    if request.method == "POST" and 'title' in request.POST:
        title = request.POST.get("title")
        ann_type = request.POST.get("ann_type")
        target = request.POST.get("target")

        deadline_date = request.POST.get("deadline_date")
        deadline_time = request.POST.get("deadline_time")
        review_stage = request.POST.get("review_stage", "").strip()
        review_document_key = request.POST.get("review_document_key", "").strip()
        review_document_name = request.POST.get("review_document_name", "").strip()

        schedule_date = request.POST.get("schedule_date")
        schedule_time = request.POST.get("schedule_time")
        venue = request.POST.get("venue")

        message = request.POST.get("message")
        circular_pdf = request.FILES.get("circular_pdf")
        if circular_pdf and not circular_pdf.name.lower().endswith(".pdf"):
            messages.error(request, "Circular attachment must be a PDF file.")
            return redirect("coordinator_dashboard")

        if not title or not ann_type or not target:
            messages.error(request, "Please fill all required fields")
            return redirect("coordinator_dashboard")

        announcement = None

        if ann_type == "deadline":
            if not deadline_date or not deadline_time:
                messages.error(request, "Deadline date and time required")
                return redirect("coordinator_dashboard")

            if review_stage and not ReviewStage.objects.filter(slug=review_stage, is_active=True).exists():
                messages.error(request, "Select a valid active review stage.")
                return redirect("coordinator_dashboard")
            if review_document_key:
                requirement = ReviewDocumentRequirement.objects.filter(
                    stage__slug=review_stage, key=review_document_key, is_active=True
                ).first()
                if not requirement:
                    messages.error(request, "Select a document that belongs to the chosen review stage.")
                    return redirect("coordinator_dashboard")
                review_document_name = requirement.name

            announcement = Announcement.objects.create(
                title=title,
                ann_type=ann_type,
                target_role=target,
                deadline_date=deadline_date,
                deadline_time=deadline_time,
                review_stage=review_stage,
                review_document_key=review_document_key,
                review_document_name=review_document_name,
                circular_pdf=circular_pdf,
                created_by_username=coordinator.username,
                created_by_name=coordinator.name
            )

        elif ann_type == "schedule":
            if not schedule_date or not schedule_time or not venue:
                messages.error(request, "Schedule date, time and venue required")
                return redirect("coordinator_dashboard")

            announcement = Announcement.objects.create(
                title=title,
                ann_type=ann_type,
                target_role=target,
                schedule_date=schedule_date,
                schedule_time=schedule_time,
                venue=venue,
                circular_pdf=circular_pdf,
                created_by_username=coordinator.username,
                created_by_name=coordinator.name
            )

        elif ann_type == "instruction":
            if not message:
                messages.error(request, "Instruction message required")
                return redirect("coordinator_dashboard")

            announcement = Announcement.objects.create(
                title=title,
                ann_type=ann_type,
                target_role=target,
                message=message,
                circular_pdf=circular_pdf,
                created_by_username=coordinator.username,
                created_by_name=coordinator.name
            )

        else:
            messages.error(request, "Invalid announcement type")
            return redirect("coordinator_dashboard")

        recipient_count = build_announcement_statuses(announcement, target)

        messages.success(request, f"Announcement successfully created and sent to {recipient_count} recipients.")
        return redirect("coordinator_dashboard")

    # Load dashboard data - ALL DATA including lists
    context = get_all_data()
    review_deadline_status = [
        build_announcement_review_status(item)
        for item in Announcement.objects.filter(
            ann_type="deadline", review_stage__gt=""
        ).order_by("-deadline_date", "-deadline_time")
    ]
    context.update({
        "coordinator": coordinator,
        "review_stages": ReviewStage.objects.prefetch_related("document_requirements").all(),
        "announcements": Announcement.objects.filter(
            created_by_username=coordinator.username
        ).order_by("-created_at"),
        "deadline_announcements": Announcement.objects.filter(
            ann_type="deadline", review_stage__gt=""
        ).order_by("-deadline_date", "-deadline_time"),
        "review_deadline_status": review_deadline_status,
        "password_updated": password_updated,
        "password_error": password_error,
    })

    return render(request, "coordinator/coord_dash.html", context)

@require_POST
def coordinator_update_announcement(request, ann_id):
    coordinator_id = request.session.get("coordinator_id")
    if not coordinator_id:
        return JsonResponse({"status": "error", "message": "Please sign in again."}, status=403)

    coordinator = get_object_or_404(Coordinator_Login, id=coordinator_id)
    announcement = get_object_or_404(
        Announcement,
        id=ann_id,
        created_by_username=coordinator.username,
    )

    old_target = announcement.target_role
    announcement.title = request.POST.get("title", "").strip()
    announcement.message = request.POST.get("message", "").strip()
    new_target = request.POST.get("target", old_target)

    if not announcement.title or new_target not in ("student", "mentor", "hod", "both", "all"):
        return JsonResponse({"status": "error", "message": "Enter a title and choose a valid audience."}, status=400)

    announcement.target_role = new_target
    if request.FILES.get("circular_pdf"):
        uploaded_pdf = request.FILES["circular_pdf"]
        if not uploaded_pdf.name.lower().endswith(".pdf"):
            return JsonResponse({"status": "error", "message": "Circular attachment must be a PDF file."}, status=400)
        announcement.circular_pdf = uploaded_pdf
    announcement.save()

    if new_target != old_target:
        announcement.announcementstatus_set.all().delete()
        recipient_count = build_announcement_statuses(announcement, new_target)
    else:
        recipient_count = announcement.announcementstatus_set.count()

    messages.success(request, f"Announcement updated successfully for {recipient_count} recipients.")
    return redirect("/coordinator/dashboard/#announce")


def logout_view(request):
    logout(request)
    return redirect("login")


@csrf_exempt
def team_partitions(total_students, team_sizes=(3, 4)):
    """Generate all possible team formations with teams of 3 and 4 members."""
    results = []

    def backtrack(remaining, current):
        if remaining == 0:
            results.append(list(current))
            return
        for size in team_sizes:
            if remaining - size >= 0:
                current.append(size)
                backtrack(remaining - size, current)
                current.pop()

    backtrack(total_students, [])

    # Normalize by counts (ignore order)
    unique = []
    final = []
    for combo in results:
        counts = (combo.count(3), combo.count(4))  # (teams of 3, teams of 4)
        if counts not in unique:
            unique.append(counts)
            final.append(counts)

    return final


def find_best_possibilities(possibilities):
    """
    Best definition (neutral & fair):
    - fewer total teams is better
    - 3 and 4 member teams are both allowed
    """
    # total teams = teams_of_3 + teams_of_4
    min_teams = min(a + b for a, b in possibilities)

    best = []
    for a, b in possibilities:
        if a + b == min_teams:
            best.append((a, b))

    return best


def calculate_team_possibilities(student_class):
    """
    Calculate team possibilities for available students in a class.
    Returns dict with total available, possibilities, and best options.
    """
    # Get all students in class
    all_class_students = Student.objects.filter(clas=student_class)
    total_in_class = all_class_students.count()
    
    # Get used students (already in teams)
    used_rolls = []
    for t in Team.objects.filter(student_class=student_class):
        if t.members:
            used_rolls.extend(t.members.split(","))
    
    # Calculate available students
    available_students = total_in_class - len(set(used_rolls))
    
    # Get possibilities if enough students
    possibilities = []
    best_possibilities = []
    
    if available_students >= 3:
        possibilities = team_partitions(available_students)
        best_possibilities = find_best_possibilities(possibilities)
    
    return {
        "total_in_class": total_in_class,
        "used_students": len(set(used_rolls)),
        "available_students": available_students,
        "possibilities": possibilities,
        "best_possibilities": best_possibilities,
        "can_form_teams": available_students >= 3
    }


from django.http import JsonResponse

def create_team(request):
    student_class = request.session.get("student_class")
    student_id = request.session.get("student_id")

    # Calculate team possibilities for the class
    team_data = calculate_team_possibilities(student_class)
    
    # Team roster imports and older records may carry a class label that differs
    # from the class inferred at login. Membership is the reliable source of truth.
    def _member_ids(raw_members):
        return [part.strip() for part in re.split(r"[,;|\n\r]+", raw_members or "") if part.strip()]

    all_teams = list(Team.objects.all().only("id", "project_title", "student_class", "domain", "members", "member_names", "leader_id", "status", "needs_update_problem", "needs_update_domain", "needs_update_members", "modification_reason"))
    used_rolls = []
    existing_team = None
    normalized_student_id = str(student_id or "").strip().casefold()
    for team in all_teams:
        team_member_ids = _member_ids(team.members)
        used_rolls.extend(team_member_ids)
        if normalized_student_id and any(member.casefold() == normalized_student_id for member in team_member_ids):
            existing_team = team

    already_created = existing_team is not None

    # Only unassigned classmates can be selected for a new team. Existing team
    # members are excluded from this pool while their team details are displayed.
    current_members = _member_ids(existing_team.members) if existing_team else []
    current_member_set = {member.casefold() for member in current_members}
    used_rolls = [member for member in used_rolls if member.casefold() not in current_member_set]
    classmates = Student.objects.filter(clas=student_class).exclude(student_id__in=used_rolls)

    # -------------------------
    # Handle form submission (POST)
    # -------------------------
    if request.method == "POST":
        if already_created:
            return JsonResponse({
                "status": "error",
                "message": "Your team already exists. Use the separate Modify Domains page when the coordinator requests a domain update."
            }, status=403)
        try:
            body = request.body.decode("utf-8")
            data = json.loads(body) if body else {}

            print("Received data:", data)

            project_title = str(data.get("project_title", "")).strip()
            domain_raw = data.get("domain", "")
            domain = domain_raw.upper() if domain_raw else ""
            members = data.get("members")  # Can be None, list, or null
            is_update = data.get("is_update", False)

            # Validation checks
            if not project_title:
                return JsonResponse({"status": "error", "message": "Project title is required."})

            if not domain:
                return JsonResponse({"status": "error", "message": "Domain is required."})

            # Determine if this is a member update or just title/domain update
            is_member_update = members is not None and len(members) > 0

            # For updates where members aren't being changed, preserve existing members
            if is_update and existing_team and not is_member_update:
                # Use existing members from database
                all_members = set(existing_team.members.split(",")) if existing_team.members else set()
                
                # Ensure leader is included (should already be there)
                if student_id not in all_members:
                    return JsonResponse({
                        "status": "error",
                        "message": "You must be part of the team!"
                    })
            else:
                # New team or explicit member update
                all_members = set(members) if members else set()
                all_members.add(student_id)

                # Check if logged-in student is part of the submitted members
                if student_id not in all_members:
                    return JsonResponse({
                        "status": "error",
                        "message": "You must be part of the team!"
                    })

                # For new teams: Check if any members are already used
                if not is_update:
                    already_used = [m for m in all_members if m in used_rolls]
                    if already_used:
                        return JsonResponse({
                            "status": "error",
                            "message": f"Student(s) {', '.join(already_used)} already in a team."
                        })

                # Validate team size (3 or 4 members) only when members are provided
                if len(all_members) not in [3, 4]:
                    return JsonResponse({
                        "status": "error",
                        "message": f"Team must have 3 or 4 members. You selected {len(all_members)}."
                    })

            # Check for duplicate project titles (exclude self if updating)
            title_qs = Team.objects.filter(project_title__iexact=project_title)
            if is_update and existing_team:
                title_qs = title_qs.exclude(id=existing_team.id)
            
            if title_qs.exists():
                return JsonResponse({
                    "status": "error",
                    "message": "Project title already exists. Please choose another."
                })

            # Get names of selected members
            member_objs = Student.objects.filter(student_id__in=all_members)
            member_names = [s.name for s in member_objs]

            if is_update and existing_team:
                # UPDATE existing team
                existing_team.project_title = project_title
                existing_team.domain = domain
                
                # Only update members if explicitly provided
                if is_member_update:
                    existing_team.members = ",".join(sorted(all_members))
                    existing_team.member_names = ",".join(member_names)
                    # Keep original leader - don't change leader on member updates
                
                # CLEAR all update flags — back to normal pending state
                existing_team.needs_update_problem = False
                existing_team.needs_update_domain = False
                existing_team.needs_update_members = False
                existing_team.modification_reason = ''
                existing_team.status = 'pending'  # Back to pending for coordinator review
                existing_team.save()
                
                return JsonResponse({
                    "status": "success", 
                    "project_title": project_title, 
                    "message": "Team updated successfully"
                })
            else:
                # CREATE new team - leader is the creator (logged-in student)
                Team.objects.create(
                    project_title=project_title,
                    student_class=student_class,
                    domain=domain,
                    members=",".join(sorted(all_members)),
                    member_names=",".join(member_names),
                    leader_id=student_id,  # Store who created the team
                    status='pending'
                )

                return JsonResponse({"status": "success", "project_title": project_title})

        except json.JSONDecodeError:
            return JsonResponse({"status": "error", "message": "Invalid JSON data received."})
        except Exception as e:
            print("Exception in create_team:", e)
            return JsonResponse({"status": "error", "message": str(e)})

    # -------------------------
    # Prepare page data for render
    # -------------------------
    members_list = []
    leader_id = None
    
    if existing_team and existing_team.members:
        ids = _member_ids(existing_team.members)
        # Get leader_id from model, or default to the first listed member for legacy teams.
        leader_id = getattr(existing_team, "leader_id", None) or (ids[0] if ids else None)
        student_names = {
            student.student_id: student.name
            for student in Student.objects.filter(student_id__in=ids)
        }
        # Preserve the roster order saved by the coordinator/team import.
        members_list = [(sid, student_names.get(sid, "Student record unavailable")) for sid in ids]

    return render(request, "student/create_team.html", {
        "classmates": classmates,
        "student_class": student_class,
        "already_created": already_created,
        "existing_team": existing_team,
        "members_list": members_list,
        "leader_id": leader_id,  # Pass leader to template
        "team_data": team_data,
        "possibilities": team_data["possibilities"],
        "best_possibilities": team_data["best_possibilities"],
        "available_students": team_data["available_students"],
        "can_form_teams": team_data["can_form_teams"],
    })


def modify_student_domain(request):
    """Dedicated student editor for coordinator-requested project-domain updates."""
    student_id = request.session.get("student_id")
    if not student_id:
        return redirect("login")

    normalized_student_id = str(student_id).strip().casefold()
    team = None
    member_ids = []
    for candidate in Team.objects.only(
        "id", "project_title", "student_class", "domain", "members",
        "member_names", "leader_id", "status", "needs_update_domain",
        "needs_update_problem", "needs_update_members", "needs_update_class", "modification_reason"
    ):
        ids = [
            part.strip() for part in re.split(r"[,;|\n\r]+", candidate.members or "")
            if part.strip()
        ]
        if any(member.casefold() == normalized_student_id for member in ids):
            team = candidate
            member_ids = ids
            break

    if not team:
        messages.info(request, "Create or join a team before opening Modify Domains.")
        return redirect("create_team")

    domain_options = [
        ("AIDS", "Artificial Intelligence & Data Science (AIDS)"),
        ("AIML", "Artificial Intelligence & Machine Learning (AIML)"),
        ("CYS", "Cyber Security (CYS)"),
        ("BW", "Blockchain & Web (BW)"),
        ("FS", "Full Stack Development (FS)"),
        ("AI", "Artificial Intelligence (AI)"),
        ("CD", "Cloud & DevOps (CD)"),
    ]

    if request.method == "POST":
        domain_submitted = "domain" in request.POST
        class_submitted = "student_class" in request.POST
        if domain_submitted and not team.needs_update_domain:
            messages.error(request, "There is no pending domain update request for this team.")
        elif class_submitted and not team.needs_update_class:
            messages.error(request, "There is no pending class / section update request for this team.")
        else:
            changed_fields = []
            if domain_submitted:
                selected_domain = request.POST.get("domain", "").strip().upper()
                allowed_domains = {value for value, _label in domain_options}
                if selected_domain not in allowed_domains:
                    messages.error(request, "Please select a valid project domain.")
                elif selected_domain == (team.domain or "").strip().upper():
                    messages.warning(request, "Please choose a different domain from the current one.")
                else:
                    team.domain = selected_domain
                    team.needs_update_domain = False
                    changed_fields.extend(["domain", "needs_update_domain"])
            if class_submitted:
                selected_class = request.POST.get("student_class", "").strip()
                if not selected_class:
                    messages.error(request, "Please enter the corrected class / section.")
                elif len(selected_class) > 50:
                    messages.error(request, "Class / section must be 50 characters or fewer.")
                elif selected_class.casefold() == (team.student_class or "").strip().casefold():
                    messages.warning(request, "Please enter a different class / section from the current one.")
                else:
                    team.student_class = selected_class
                    team.needs_update_class = False
                    changed_fields.extend(["student_class", "needs_update_class"])
            if changed_fields:
                remaining_updates = (
                    team.needs_update_problem or team.needs_update_members
                    or team.needs_update_domain or team.needs_update_class
                )
                if not remaining_updates:
                    team.status = "pending"
                    team.modification_reason = ""
                changed_fields.extend(["status", "modification_reason"])
                team.save(update_fields=list(dict.fromkeys(changed_fields)))
                messages.success(
                    request,
                    "Requested team details updated successfully. The coordinator can now review the changes."
                )
                return redirect("modify_domain")

    students = {
        student.student_id: student.name
        for student in Student.objects.filter(student_id__in=member_ids)
    }
    leader_id = team.leader_id or (member_ids[0] if member_ids else None)
    members_list = [
        {"student_id": sid, "name": students.get(sid, "Student record unavailable"),
         "is_leader": sid == leader_id}
        for sid in member_ids
    ]

    return render(request, "student/modify_domain.html", {
        "team": team,
        "members_list": members_list,
        "domain_options": domain_options,
        "domain_update_count": int(bool(team.needs_update_domain)) + int(bool(team.needs_update_class)),
        "domain_update_requested": team.needs_update_domain,
        "class_update_requested": team.needs_update_class,
        "current_domain": (team.domain or "").strip().upper(),
    })

def view_mentor(request):
    return render(request, "accounts/view_mentor.html")

def add_men(request):
    if "mentor_id" not in request.session:
        return JsonResponse({"status": "error", "message": "Not logged in"}, status=401)

    mentor_created = False
    primary_domain = experience = alternative_domains_list = ""
    username = mentor_name = None

    username = request.session.get("username")
    mentor_name = request.session.get("mentor_name")

    try:
        mentor = Mentor.objects.get(username=username)
        mentor_created = True
        primary_domain = mentor.primary_domain
        experience = mentor.experience
        # Split alternative domains into list for template
        alternative_domains_list = mentor.alternative_domains.split(",") if mentor.alternative_domains else []
    except Mentor.DoesNotExist:
        pass

    if request.method == "POST":
        try:
            data = json.loads(request.body)
            primary_domain = data.get("primary_domain")
            experience = data.get("experience")
            alt_domains = data.get("alt_domains", [])
            alternative_domains = ",".join(alt_domains)

            Mentor.objects.update_or_create(
                username=username,
                defaults={
                    "name": mentor_name,
                    "primary_domain": primary_domain,
                    "experience": experience,
                    "alternative_domains": alternative_domains
                }
            )

            return JsonResponse({"status": "success"})

        except Exception as e:
            return JsonResponse({"status": "error", "message": str(e)}, status=500)

    context = {
        "mentor_created": mentor_created,
        "primary_domain": primary_domain,
        "experience": experience,
        "alternative_domains": alternative_domains_list,
        "username": username,
        "mentor_name": mentor_name
    }
    return render(request, "mentor/add_men.html", context)


from .models import Team, Mentor, AllocationResult


def allocate_view(request):
    """
    Show saved allocations on refresh, and run ML only for the explicit
    allocation action. This prevents a page refresh after manual edits from
    silently overwriting those edits with a fresh ML result.
    """
    from django.db import close_old_connections, transaction

    # A successful manual save redirects here in saved mode. Read the database
    # as the source of truth instead of running the ML allocator again.
    if request.GET.get("saved") == "1" or request.GET.get("run") != "1":
        teams_qs = list(Team.objects.all())
        teams_data = [{
            "id": team.id,
            "name": team.project_title,
            "domain": team.domain,
            "member_names": team.member_names or "",
            "members": team.members or "",
            "leader_id": team.leader_id or "",
        } for team in teams_qs]

        mentors_qs = list(Mentor.objects.all())
        mentors_data = []
        for mentor in mentors_qs:
            alt_list = [
                domain.strip()
                for domain in (mentor.alternative_domains or "").split(",")
                if domain.strip()
            ]
            mentors_data.append({
                "id": mentor.id,
                "name": mentor.name,
                "domain": mentor.primary_domain,
                "alt_domains": json.dumps(alt_list),
            })

        # Build the manual editor from Team records, not AllocationResult rows.
        # Team is the source of truth for project titles and member rosters;
        # allocation rows only provide the optional mentor assignment.
        import re
        import unicodedata

        def _allocation_title_key(value):
            value = unicodedata.normalize("NFKC", str(value or "")).casefold()
            return " ".join(re.sub(r"[^\w]+", " ", value, flags=re.UNICODE).split())

        saved_by_title = {}
        for saved in AllocationResult.objects.all().order_by("-id"):
            key = _allocation_title_key(saved.team_name)
            if key and key not in saved_by_title:
                saved_by_title[key] = saved

        allocations = []
        seen_team_titles = set()
        for team in sorted(teams_qs, key=lambda item: (item.project_title or "").casefold()):
            title = (team.project_title or "").strip()
            key = _allocation_title_key(title)
            if not title or not key or key in seen_team_titles:
                continue
            seen_team_titles.add(key)
            saved = saved_by_title.get(key)
            allocations.append({
                "team_name": title,
                "team_domain": (saved.team_domain if saved and saved.team_domain else team.domain or ""),
                "mentor_name": saved.mentor_name if saved else "",
                "mentor_domain": saved.mentor_domain if saved else "",
                "similarity_score": saved.similarity_score if saved else 0,
                "experience": saved.experience if saved else "",
                "reason": saved.reason if saved else "",
            })

        assigned_rows = [row for row in allocations if row["mentor_name"]]
        avg_similarity = round(
            sum(float(row["similarity_score"] or 0) for row in assigned_rows) / len(assigned_rows), 1
        ) if assigned_rows else 0

        return render(request, "coordinator/men_team_result.html", {
            "allocations": allocations,
            "teams_data": teams_data,
            "mentors_data": mentors_data,
            "avg_similarity": avg_similarity,
            "mentors_missing": not bool(mentors_qs),
        })

    # Read all input data up front so no lazy QuerySet is evaluated after ML work.
    teams_qs = list(Team.objects.all())
    teams = [
        {"id": t.id, "name": t.project_title, "domain": t.domain}
        for t in teams_qs
    ]
    teams_data = [{
        "id": t.id,
        "name": t.project_title,
        "domain": t.domain,
        "member_names": t.member_names or "",
        "members": t.members or "",
        "leader_id": t.leader_id or "",
    } for t in teams_qs]

    if not teams:
        return render(request, "coordinator/men_team_result.html", {
            "allocations": [], "teams_data": [], "mentors_data": [],
            "avg_similarity": 0, "error": "No teams available."
        })

    mentors_qs = list(Mentor.objects.all())
    mentors = []
    mentors_data = []
    for mentor in mentors_qs:
        alt_list = [
            domain.strip()
            for domain in (mentor.alternative_domains or "").split(",")
            if domain.strip()
        ]
        mentors.append({
            "id": mentor.id,
            "domain": mentor.primary_domain,
            "name": mentor.name,
            "experience": "Expert" if mentor.experience >= 4 else "Beginner",
            "alt_domains": alt_list,
        })
        mentors_data.append({
            "id": mentor.id,
            "name": mentor.name,
            "domain": mentor.primary_domain,
            "alt_domains": json.dumps(alt_list),
        })

    if not mentors:
        return render(request, "coordinator/men_team_result.html", {
            "allocations": [], "teams_data": teams_data, "mentors_data": [],
            "avg_similarity": 0,
            "error": "No mentor/guide records are available yet. Upload the mentor roster to enable manual or ML allocation.",
            "mentors_missing": True,
        })

    # The ML step may take long enough for the database server to close an idle
    # connection. Close it before computation and reopen a fresh one for saving.
    close_old_connections()
    allocations_df = allocate_mentors_ml(teams, mentors)

    if allocations_df is None or allocations_df.empty:
        close_old_connections()
        return render(request, "coordinator/men_team_result.html", {
            "allocations": [], "teams_data": teams_data,
            "mentors_data": mentors_data, "avg_similarity": 0,
            "error": "The allocation engine did not return any allocations."
        })

    allocations_df = allocations_df.copy()
    allocations_df.rename(columns={
        "Team": "team_name",
        "Team Domain": "team_domain",
        "Mentor": "mentor_name",
        "Mentor Domain": "mentor_domain",
        "Mentor Alt Domains": "alt_domains",
        "Experience": "experience",
        "Similarity Score": "similarity_score",
        "Reason": "reason",
    }, inplace=True)

    required_columns = [
        "team_name", "team_domain", "mentor_name", "mentor_domain",
        "alt_domains", "experience", "similarity_score", "reason",
    ]
    missing_columns = [column for column in required_columns if column not in allocations_df.columns]
    if missing_columns:
        close_old_connections()
        raise ValueError(
            "Allocation engine returned incomplete data: " + ", ".join(missing_columns)
        )

    allocations_df["alt_domains"] = allocations_df["alt_domains"].fillna("").apply(
        lambda value: value if isinstance(value, str) else ", ".join(value)
    )
    allocations_df["similarity_score"] = allocations_df["similarity_score"].fillna(0).astype(float)
    avg_similarity = round(allocations_df["similarity_score"].mean(), 1)

    # Reconnect after ML and use bulk writes. update_or_create() performed
    # multiple round trips per team and was fragile on a dropped TiDB connection.
    close_old_connections()
    existing_by_name = {}
    existing_rows = AllocationResult.objects.filter(
        team_name__in=allocations_df["team_name"].astype(str).tolist()
    ).order_by("-id")
    duplicate_allocation_ids = []
    for existing in existing_rows:
        if existing.team_name in existing_by_name:
            duplicate_allocation_ids.append(existing.id)
        else:
            existing_by_name[existing.team_name] = existing

    to_update = []
    to_create = []
    for row in allocations_df[required_columns].to_dict(orient="records"):
        team_name = str(row["team_name"])
        values = {
            "team_domain": str(row["team_domain"] or ""),
            "mentor_name": str(row["mentor_name"] or ""),
            "mentor_domain": str(row["mentor_domain"] or ""),
            "alt_domains": str(row["alt_domains"] or ""),
            "experience": str(row["experience"] or ""),
            "similarity_score": float(row["similarity_score"] or 0),
            "reason": str(row["reason"] or ""),
        }
        existing = existing_by_name.get(team_name)
        if existing:
            for field, value in values.items():
                setattr(existing, field, value)
            to_update.append(existing)
        else:
            to_create.append(AllocationResult(team_name=team_name, **values))

    close_old_connections()
    with transaction.atomic():
        if duplicate_allocation_ids:
            AllocationResult.objects.filter(
                pk__in=duplicate_allocation_ids
            ).delete()
        if to_update:
            AllocationResult.objects.bulk_update(
                to_update,
                ["team_domain", "mentor_name", "mentor_domain", "alt_domains",
                 "experience", "similarity_score", "reason"],
                batch_size=100,
            )
        if to_create:
            AllocationResult.objects.bulk_create(to_create, batch_size=100)

    allocations = allocations_df[required_columns].to_dict(orient="records")
    close_old_connections()
    return render(request, "coordinator/men_team_result.html", {
        "allocations": allocations,
        "teams_data": teams_data,
        "mentors_data": mentors_data,
        "avg_similarity": avg_similarity,
    })


@csrf_exempt
def save_allocations(request):
    """
    Save coordinator-entered team/mentor assignments.
    Manual entries must reference existing Team and Mentor records.
    """
    if request.method != "POST":
        return JsonResponse({"status": "fail", "message": "POST required"}, status=400)

    try:
        from django.db import transaction
        from django.db.models import Q

        data = json.loads(request.body)
        allocations = data.get("allocations", [])
        deleted_team_names = [
            str(name).strip() for name in data.get("deletedTeamNames", [])
            if str(name).strip()
        ]

        # Deletion is an independent operation. Do not let unrelated invalid
        # rows in the editor prevent a coordinator from removing a confirmed row.
        if deleted_team_names and data.get("deleteOnly", False):
            from django.db import transaction
            deleted_keys = {
                " ".join(name.replace("\u00a0", " ").split()).casefold()
                for name in deleted_team_names
            }
            from django.db.models import Q
            delete_query = Q()
            for name in deleted_team_names:
                delete_query |= Q(team_name__iexact=name)
            with transaction.atomic():
                deleted_count, _ = AllocationResult.objects.filter(delete_query).delete()

            return JsonResponse({
                "status": "success",
                "saved": 0,
                "deleted": deleted_count,
                "message": f"{deleted_count} allocation(s) removed successfully."
            })

        prepared = []
        errors = []
        submitted_team_keys = set()

        # Load only the small set of Team fields needed for title resolution once.
        # Normalize whitespace/case so Excel titles with NBSP or repeated spaces
        # still match the corresponding saved Team record.
        import re
        import unicodedata

        def _manual_team_title_key(value):
            value = unicodedata.normalize("NFKC", str(value or "")).casefold()
            # Treat hyphens, apostrophes, slashes and all other punctuation as
            # separators so harmless title-format differences still match.
            return " ".join(re.sub(r"[^\w]+", " ", value, flags=re.UNICODE).split())

        team_title_lookup = {}
        team_title_candidates = []
        for candidate in Team.objects.only("id", "project_title", "domain", "members"):
            candidate_key = _manual_team_title_key(candidate.project_title)
            if candidate_key:
                team_title_lookup.setdefault(candidate_key, []).append(candidate)
                team_title_candidates.append((candidate_key, candidate))

        # Fetch only saved allocations whose names are in this submitted batch.
        # Never scan the entire AllocationResult table on the Render free instance.
        requested_names = list(dict.fromkeys(
            str(item.get("teamName") or "").strip()
            for item in allocations if str(item.get("teamName") or "").strip()
        ))
        saved_query = Q()
        for requested_name in requested_names:
            saved_query |= Q(team_name__iexact=requested_name)
        saved_allocation_lookup = {}
        if requested_names:
            for saved in AllocationResult.objects.filter(saved_query).only("id", "team_name"):
                saved_key = _manual_team_title_key(saved.team_name)
                if saved_key:
                    saved_allocation_lookup.setdefault(saved_key, []).append(saved)

        # Resolve mentors from one small roster read rather than one SQL query
        # per edited row.
        mentor_lookup = {}
        for mentor_obj in Mentor.objects.only(
            "id", "name", "username", "primary_domain", "alternative_domains", "experience"
        ):
            for mentor_key in {
                " ".join(str(mentor_obj.name or "").split()).casefold(),
                " ".join(str(mentor_obj.username or "").split()).casefold(),
            }:
                if mentor_key:
                    mentor_lookup.setdefault(mentor_key, []).append(mentor_obj)

        for index, alloc in enumerate(allocations, start=1):
            team_value = (alloc.get("teamName") or "").strip()
            mentor_value = (alloc.get("mentorName") or "").strip()
            if not team_value and not mentor_value:
                continue
            if not team_value or not mentor_value:
                errors.append(f"Row {index}: both team and mentor are required.")
                continue

            # Resolve using normalized project titles; saved allocations are
            # still queried by the submitted title for legacy renamed teams.
            normalized_team = _manual_team_title_key(team_value)
            if normalized_team in submitted_team_keys:
                errors.append(
                    f"Row {index}: this project appears more than once in the submitted list. "
                    "Keep one allocation row per project."
                )
                continue
            submitted_team_keys.add(normalized_team)
            team_matches = team_title_lookup.get(normalized_team, [])[:2]
            saved_matches = saved_allocation_lookup.get(normalized_team, [])[:2]

            # If punctuation/spacing normalization was not enough, allow only a
            # very close, unique title match. Candidate titles were loaded once.
            if not team_matches and normalized_team:
                from difflib import SequenceMatcher
                close_matches = [
                    (SequenceMatcher(None, normalized_team, candidate_key).ratio(), candidate)
                    for candidate_key, candidate in team_title_candidates
                ]
                close_matches = sorted(close_matches, key=lambda item: item[0], reverse=True)
                if close_matches and close_matches[0][0] >= 0.94 and (
                    len(close_matches) == 1 or close_matches[0][0] > close_matches[1][0]
                ):
                    team_matches = [close_matches[0][1]]

            # An existing allocation can still be edited if its Team row was
            # removed or renamed. Only a brand-new allocation requires a Team.
            if saved_matches:
                target_team_name = saved_matches[0].team_name
                team_record = team_matches[0] if len(team_matches) == 1 else None
            elif len(team_matches) == 1:
                team_record = team_matches[0]
                target_team_name = team_record.project_title
            elif not team_matches:
                errors.append(
                    f"Row {index}: no Team record closely matches '{team_value}'. "
                    "Restore/import this project in Team Roster before its first manual allocation."
                )
                continue
            else:
                errors.append(
                    f"Row {index}: team '{team_value}' matches multiple Team records. "
                    "Resolve duplicate project titles before creating a new allocation."
                )
                continue

            # The Team record is the source of truth for manual allocation.
            # Do not query the Student table here: roster imports may already have
            # stored member IDs in Team, and this extra lookup caused TiDB timeouts.
            # Student completeness is validated during the student/team import flow.

            # Manual mentor assignment only needs a mentor; domain fields are optional.
            normalized_mentor = " ".join(mentor_value.split()).casefold()
            mentor_matches = mentor_lookup.get(normalized_mentor, [])[:2]
            mentor_by_id = {mentor.pk: mentor for mentor in mentor_matches}
            if len(mentor_by_id) != 1:
                errors.append(
                    f"Row {index}: mentor '{mentor_value}' was not found or is ambiguous. "
                    "Use a unique mentor name or username."
                )
                continue

            prepared.append((team_record, target_team_name, next(iter(mentor_by_id.values())), alloc))

        if errors:
            return JsonResponse({
                "status": "fail",
                "message": "Please correct the listed rows. No manual allocations were saved.",
                "errors": errors[:20],
            }, status=400)

        if not prepared and not deleted_team_names:
            return JsonResponse({
                "status": "fail",
                "message": "Enter at least one complete team and mentor assignment, or remove an existing allocation."
            }, status=400)

        to_create = []
        to_update = []
        # Preserve the newest saved row for each project and remove older
        # exact/case-insensitive duplicates when that project is saved again.
        existing_for_update = {}
        duplicate_allocation_ids = set()
        for matches in saved_allocation_lookup.values():
            for saved in sorted(matches, key=lambda item: item.id, reverse=True):
                saved_key = _manual_team_title_key(saved.team_name)
                if saved_key in existing_for_update:
                    duplicate_allocation_ids.add(saved.id)
                else:
                    existing_for_update[saved_key] = saved

        for team, target_team_name, mentor, alloc in prepared:
            values = {
                "team_domain": (alloc.get("teamDomain") or "").strip()
                    or (team.domain if team else "") or "",
                "mentor_name": mentor.name,
                "mentor_domain": (alloc.get("mentorDomain") or "").strip()
                    or mentor.primary_domain or "",
                "experience": "Expert" if (mentor.experience or 0) >= 4 else "Beginner",
                "similarity_score": 0,
                "reason": "Manually assigned by coordinator",
                "alt_domains": mentor.alternative_domains or "",
            }
            existing = existing_for_update.get(_manual_team_title_key(target_team_name))
            if existing:
                for field, value in values.items():
                    setattr(existing, field, value)
                to_update.append(existing)
            else:
                to_create.append(AllocationResult(team_name=target_team_name, **values))

        with transaction.atomic():
            if deleted_team_names:
                delete_query = Q()
                for name in deleted_team_names:
                    delete_query |= Q(team_name__iexact=name)
                AllocationResult.objects.filter(delete_query).delete()
            if duplicate_allocation_ids:
                AllocationResult.objects.filter(
                    pk__in=duplicate_allocation_ids
                ).delete()
            if to_update:
                AllocationResult.objects.bulk_update(
                    to_update,
                    ["team_domain", "mentor_name", "mentor_domain", "experience",
                     "similarity_score", "reason", "alt_domains"],
                    batch_size=50,
                )
            if to_create:
                AllocationResult.objects.bulk_create(to_create, batch_size=50)

        return JsonResponse({
            "status": "success",
            "saved": len(prepared),
            "deleted": len(deleted_team_names) + len(duplicate_allocation_ids),
            "message": (
                f"{len(prepared)} allocation(s) saved, "
                f"{len(deleted_team_names)} requested removal(s), and "
                f"{len(duplicate_allocation_ids)} duplicate record(s) cleaned up."
            )
        })

    except Exception as e:
        print("Manual allocation save error:", e)
        import traceback
        traceback.print_exc()
        return JsonResponse({"status": "fail", "message": str(e)}, status=500)

from django.shortcuts import render, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.db.models import Avg

@login_required
def student_result_view(request):
    """
    View for students to see their assigned mentor.
    Fetches the team associated with the logged-in student and shows mentor details.
    """
    try:
        # Get the team where current user is a member
        # Adjust this query based on your Team model's relationship to User
        team = Team.objects.filter(members=request.user).first() or \
               Team.objects.filter(leader=request.user).first() or \
               Team.objects.filter(user=request.user).first()
        
        if not team:
            return render(request, "student/student_result.html", {
                "allocation": None,
                "error": "You are not associated with any team."
            })
        
        # Get allocation for this team
        allocation = AllocationResult.objects.filter(team_name=team.project_title).first()
        
        if not allocation:
            return render(request, "student/student_result.html", {
                "allocation": None,
                "error": "Mentor allocation not found for your team."
            })
        
        context = {
            "allocation": allocation,
            "team": team
        }
        
        return render(request, "student/student_result.html", context)
        
    except Exception as e:
        return render(request, "student/student_result.html", {
            "allocation": None,
            "error": str(e)
        })


@login_required
def mentor_result_view(request):
    """
    View for mentors to see their assigned teams.
    Fetches all allocations where the logged-in mentor is assigned.
    """
    try:
        # Get mentor profile for current user
        # Adjust this query based on your Mentor model's relationship to User
        mentor = Mentor.objects.filter(user=request.user).first() or \
                 Mentor.objects.filter(email=request.user.email).first() or \
                 Mentor.objects.filter(name=request.user.get_full_name()).first()
        
        if not mentor:
            return render(request, "mentor/mentor_result.html", {
                "allocations": [],
                "error": "Mentor profile not found."
            })
        
        # Get all allocations for this mentor
        allocations = AllocationResult.objects.filter(mentor_name=mentor.name)
        
        # Calculate statistics
        unique_domains = allocations.values_list('team_domain', flat=True).distinct()
        avg_similarity = allocations.aggregate(Avg('similarity_score'))['similarity_score__avg'] or 0
        
        context = {
            "allocations": allocations,
            "unique_domains": list(unique_domains),
            "avg_similarity": round(avg_similarity, 1),
            "active_count": allocations.count(),
            "mentor": mentor
        }
        
        return render(request, "mentor/mentor_result.html", context)
        
    except Exception as e:
        return render(request, "mentor/mentor_result.html", {
            "allocations": [],
            "error": str(e)
        })

# views.py

from django.conf import settings
from .models import Team, Mentor, AllocationResult, Stu_Login, Mentor_Login

def get_logged_in_student(request):
    """Helper to get student info from session"""
    student_id = request.session.get('student_id')
    student_name = request.session.get('student_name')
    student_class = request.session.get('student_class')
    return {
        'id': student_id,
        'name': student_name,
        'class': student_class
    }

def get_logged_in_mentor(request):
    """Helper to get mentor info from session - uses name only"""
    # Your session has: ['mentor_id', 'mentor_name'] (no username)
    mentor_id = request.session.get('mentor_id')
    mentor_name = request.session.get('mentor_name')
    
    print("Session keys:", list(request.session.keys()))
    print("Mentor ID from session:", mentor_id)
    print("Mentor name from session:", mentor_name)
    
    return {
        'id': mentor_id,
        'name': mentor_name
    }

def student_result_view(request):
    """
    View for students to see their assigned mentor.
    Uses session data from your custom login system.
    """
    # Check if student is logged in (custom auth)
    student_info = get_logged_in_student(request)
    
    if not student_info['id']:
        # Try Django's auth as fallback
        if not request.user.is_authenticated:
            from django.shortcuts import redirect
            return redirect('/login/')
        # If using Django auth, get student by username
        student_name = request.user.get_full_name() or request.user.username
    else:
        student_name = student_info['name']
    
    try:
        # Find team where this student is a member
        # Since members is TextField, we search in it
        teams = Team.objects.all()
        student_team = None
        
        for team in teams:
            # Check if student name or ID is in members or member_names
            member_names = team.member_names or ''
            members = team.members or ''
            
            if (student_name in member_names) or (student_info.get('id') in members):
                student_team = team
                break
        
        if not student_team:
            return render(request, "student/student_result.html", {
                "allocation": None,
                "error": "You are not associated with any team.",
                "student": student_info
            })
        
        # Get allocation for this team
        allocation = AllocationResult.objects.filter(team_name=student_team.project_title).first()
        
        if not allocation:
            return render(request, "student/student_result.html", {
                "allocation": None,
                "error": "Mentor allocation not found for your team.",
                "team": student_team,
                "student": student_info
            })
        
        return render(request, "student/student_result.html", {
            "allocation": allocation,
            "team": student_team,
            "student": student_info
        })
        
    except Exception as e:
        return render(request, "student/student_result.html", {
            "allocation": None,
            "error": str(e),
            "student": student_info
        })


def mentor_result_view(request):
    """
    View for mentors to see their assigned teams.
    Uses mentor_name from session to match AllocationResult.
    """
    mentor_info = get_logged_in_mentor(request)
    
    # Check if mentor is logged in (by name)
    if not mentor_info['name']:
        # Fallback to Django user if available
        if request.user.is_authenticated:
            mentor_info['name'] = request.user.get_full_name() or request.user.username
        else:
            return redirect('/login/')
    
    try:
        # Search by the exact mentor name first. Avoid a broad first-name
        # fallback because it can accidentally include another mentor's teams.
        search_name = mentor_info['name']
        allocation_qs = AllocationResult.objects.filter(
            mentor_name__iexact=search_name
        ).order_by("-id")

        # Keep the newest allocation row for each normalized project title.
        # AllocationResult is legacy data and may contain repeated rows.
        import re
        import unicodedata
        allocations = []
        seen_titles = set()
        for allocation in allocation_qs:
            title_key = " ".join(re.sub(
                r"[^\w]+", " ",
                unicodedata.normalize("NFKC", str(allocation.team_name or "")).casefold()
            ).split())
            if not title_key or title_key in seen_titles:
                continue
            seen_titles.add(title_key)
            allocations.append(allocation)

        if not allocations:
            return render(request, "mentor/mentor_result.html", {
                "allocations": [],
                "error": "No teams assigned to you yet.",
                "mentor": mentor_info,
                "unique_domains": [],
                "avg_similarity": 0,
                "active_count": 0
            })

        unique_domains = sorted({
            allocation.team_domain for allocation in allocations
            if allocation.team_domain
        })
        avg_similarity = sum(
            float(allocation.similarity_score or 0) for allocation in allocations
        ) / len(allocations)

        context = {
            "allocations": allocations,
            "unique_domains": unique_domains,
            "avg_similarity": round(avg_similarity, 1),
            "active_count": len(allocations),
            "mentor": mentor_info,
            "error": None
        }
        
        return render(request, "mentor/mentor_result.html", context)
        
    except Exception as e:
        print(f"Error in mentor_result_view: {str(e)}")
        return render(request, "mentor/mentor_result.html", {
            "allocations": [],
            "error": str(e),
            "mentor": mentor_info,
            "unique_domains": [],
            "avg_similarity": 0,
            "active_count": 0
        })


def _get_mentor_allocation(request, mentor_name):
    """Return the selected team allocation, never an arbitrary first team."""
    allocations = AllocationResult.objects.filter(mentor_name=mentor_name).order_by("team_name")
    selected_team = (request.GET.get("team_name") or "").strip()
    if selected_team:
        return allocations.filter(team_name=selected_team).first()
    if allocations.count() == 1:
        return allocations.first()
    return None


def _mentor_review_hub(request, template_name):
    mentor_name = request.session.get("mentor_name")
    username = request.session.get("username")
    allocations = AllocationResult.objects.filter(
        mentor_name=mentor_name
    ).order_by("-id")
    allocated_teams = []
    seen_team_titles = set()
    stage_slug = {
        "mentor/review_men/zero_men.html": "zeroth-review",
        "mentor/review_men/1_men.html": "first-review",
        "mentor/review_men/2_men.html": "second-review",
        "mentor/review_men/3_men.html": "third-review",
    }.get(template_name)
    review_stage = ReviewStage.objects.filter(slug=stage_slug, is_active=True).first() if stage_slug else None
    requirements = list(
        ReviewDocumentRequirement.objects.filter(stage=review_stage, is_active=True).order_by("order", "id")
    ) if review_stage else []

    for allocation in allocations:
        import re
        import unicodedata
        title_key = " ".join(re.sub(
            r"[^\w]+", " ",
            unicodedata.normalize("NFKC", str(allocation.team_name or "")).casefold()
        ).split())
        if not title_key or title_key in seen_team_titles:
            continue
        seen_team_titles.add(title_key)

        team = Team.objects.filter(project_title__iexact=allocation.team_name).first()
        members = [
            name.strip() for name in (team.member_names or "").split(",")
            if name.strip()
        ] if team else []
        uploaded = {
            item.file_type: item
            for item in ProjectFile.objects.filter(team_name=allocation.team_name, review_type={
                "zeroth-review": "zero", "first-review": "one",
                "second-review": "two", "third-review": "three",
            }.get(stage_slug, "one"))
        }
        documents = [{
            "name": requirement.name,
            "key": requirement.key,
            "required": requirement.is_required,
            "file": uploaded.get(requirement.key),
        } for requirement in requirements]
        allocated_teams.append({
            "team_name": allocation.team_name,
            "team_members": members,
            "team_domain": (team.domain if team else allocation.team_domain) or "",
            "review_documents": documents,
        })
    return render(request, template_name, {
        "mentor_name": mentor_name,
        "username": username,
        "allocated_teams": allocated_teams,
        "team_count": len(allocated_teams),
        "review_stage": review_stage,
        # Backward-compatible context for older template fragments.
        "team_name": allocated_teams[0]["team_name"] if len(allocated_teams) == 1 else None,
        "team_members": allocated_teams[0]["team_members"] if len(allocated_teams) == 1 else [],
    })


def zero_men(request):
    return _mentor_review_hub(request, "mentor/review_men/zero_men.html")


def one_men(request):
    return _mentor_review_hub(request, "mentor/review_men/1_men.html")


def two_men(request):
    return _mentor_review_hub(request, "mentor/review_men/2_men.html")


def three_men(request):
    return _mentor_review_hub(request, "mentor/review_men/3_men.html")


def serve_pdf(request, team_name, pdf_type):
    """
    Serve PDF from Cloudinary via direct URL (iframe-safe)
    """
    from allocation.models import TeamDocument  # nee create panna model (next step)

    doc = TeamDocument.objects.filter(
        team_name=team_name,
        doc_type=pdf_type
    ).first()

    if not doc or not doc.file_url:
        raise Http404("PDF not found")

    return redirect(doc.file_url)

import os
from django.views.decorators.http import require_http_methods

from .models import AllocationResult, ProjectFile, ProjectRemarks, ZerothReviewRemark, Annotation

from .models import ZerothReviewRemark, AllocationResult, ProjectFile

def zero_review(request):
    print("\n🟢 zero_review CALLED")
    mentor_name = request.session.get("mentor_name")
    username = request.session.get("username")
    print("mentor_name:", mentor_name)
    print("username:", username)
    print("method:", request.method)

    # ==================== POST: SAVE REMARKS ====================
    if request.method == "POST":
        try:
            raw_body = request.body.decode('utf-8')
            print("🔥 RAW REQUEST BODY (first 500 chars):", raw_body[:500])
            
            data = json.loads(raw_body)
            remarks = data.get("remarks", [])
            deleted = data.get("deleted", [])
            print("Incoming remarks count:", len(remarks))

            allocation = _get_mentor_allocation(request, mentor_name)
            if not allocation:
                return JsonResponse({"status": "fail", "message": "Team not found"}, status=404)

            team_name = allocation.team_name
            inserted = updated = deleted_count = 0

            # Handle deletions - FILTER BY file_type="abstract"
            if deleted:
                for heading in deleted:
                    heading = heading.strip()
                    if not heading:
                        continue
                    count, _ = ZerothReviewRemark.objects.filter(
                        team_name=team_name, mentor_name=mentor_name, heading=heading, file_type="abstract"
                    ).delete()
                    if count == 0:
                        count, _ = ZerothReviewRemark.objects.filter(
                            team_name=team_name, mentor_name=mentor_name, heading__icontains=heading[:50], file_type="abstract"
                        ).delete()
                    deleted_count += count

            # Handle saves/updates
            for r in remarks:
                heading = (r.get("heading") or "").strip()
                remark = (r.get("remark") or "").strip()
                color = r.get("color") or "#ffe066"
                
                # 🔥 CRITICAL: Extract coordinates
                coordinates = r.get("coordinates")
                print(f"\n🔥 PROCESSING REMARK: '{heading[:40]}...'")
                print(f"🔥 Raw coordinates from frontend: {type(coordinates)} = {coordinates is not None}")
                
                if not heading or not remark:
                    print("Skipping - missing heading or remark")
                    continue

                # Convert coordinates to JSON string
                if coordinates is None:
                    coords_json = "{}"
                elif isinstance(coordinates, dict):
                    coords_json = json.dumps(coordinates)
                    print(f"🔥 Dict converted to JSON string, length: {len(coords_json)}")
                elif isinstance(coordinates, str):
                    coords_json = coordinates
                else:
                    coords_json = "{}"

                print(f"🔥 coords_json to save (first 100 chars): {coords_json[:100]}")

                # 🔥 METHOD 1: Try update_or_create first
                try:
                    obj, created = ZerothReviewRemark.objects.update_or_create(
                        team_name=team_name,
                        mentor_name=mentor_name,
                        heading=heading,
                        file_type="abstract",  # 🔥 MOVED to lookup fields
                        defaults={
                            "remark": remark,
                            "color": color,
                            "coordinates": coords_json,
                        },
                    )
                    print(f"🔥 update_or_create result: created={created}, id={obj.id}")
                    print(f"🔥 Saved coordinates in DB: {obj.coordinates[:100] if obj.coordinates else 'EMPTY'}")
                    
                except Exception as e:
                    print(f"🔥 update_or_create failed: {e}")
                    # 🔥 METHOD 2: Fallback - delete and recreate
                    ZerothReviewRemark.objects.filter(
                        team_name=team_name,
                        mentor_name=mentor_name,
                        heading=heading,
                        file_type="abstract"
                    ).delete()
                    
                    obj = ZerothReviewRemark.objects.create(
                        team_name=team_name,
                        mentor_name=mentor_name,
                        heading=heading,
                        remark=remark,
                        color=color,
                        coordinates=coords_json,
                        file_type="abstract"
                    )
                    print(f"🔥 Created new record after delete, id={obj.id}")
                    created = True

                if created:
                    inserted += 1
                else:
                    updated += 1

            return JsonResponse({
                "status": "success",
                "inserted": inserted,
                "updated": updated,
                "deleted": deleted_count,
            })

        except Exception as e:
            print("❌ POST ERROR:", e)
            import traceback
            traceback.print_exc()
            return JsonResponse({"status": "fail", "message": str(e)}, status=500)

    # ==================== GET: DISPLAY PAGE ====================
    allocation = _get_mentor_allocation(request, mentor_name)
    if not allocation:
        return render(request, "mentor/review_men/men_doc/zero_paper/zero_review.html")

    team_name = allocation.team_name
    print("Team:", team_name)

    # Load remarks - FILTER BY file_type="abstract"
    saved_remarks = ZerothReviewRemark.objects.filter(
        team_name=team_name, mentor_name=mentor_name, file_type="abstract"
    ).order_by("id")
    print("🔥 Loaded remarks from DB:", saved_remarks.count())

    # Parse coordinates
    for r in saved_remarks:
        raw_coords = r.coordinates
        print(f"\n🔥 DB Record: heading='{r.heading[:40]}...'")
        print(f"🔥 Raw coordinates from DB: {repr(raw_coords) if raw_coords else 'None/Empty'}")
        
        try:
            if raw_coords and raw_coords.strip() and raw_coords != "{}":
                r.parsed_coordinates = json.loads(raw_coords)
                print(f"🔥 Successfully parsed coordinates: {str(r.parsed_coordinates)[:100]}")
            else:
                r.parsed_coordinates = {}
                print(f"🔥 Empty or default coordinates, set to {{}}")
        except Exception as e:
            print(f"❌ Failed to parse coordinates: {e}")
            r.parsed_coordinates = {}

    # Get PDF URL
    project_file = ProjectFile.objects.filter(team_name=team_name, file_type="abstract").first()
    
    if not project_file:
        return render(request, "mentor/review_men/men_doc/zero_paper/zero_review.html", {
            "zero_review": False
        })

    pdf_url = project_file.cloudinary_url

    return render(
        request,
        "mentor/review_men/men_doc/zero_paper/zero_review.html",
        {
            "mentor_name": mentor_name,
            "username": username,
            "team_name": team_name,
            "pdf_url": pdf_url,
            "saved_remarks": saved_remarks,
            "zero_review": True,
        },
    )

# ─────────────────────────────────────────────
# NEW: API - Save Annotation
# ─────────────────────────────────────────────
@csrf_exempt
@require_http_methods(["POST"])
def save_annotation(request):
    """Save a PDF highlight against the exact team, review stage and document."""
    try:
        data = json.loads(request.body)
        mentor_name = request.session.get("mentor_name")
        if not mentor_name:
            return JsonResponse({"status": "fail", "message": "Mentor login required"}, status=401)

        team_name = data.get("team_name")
        review_stage = data.get("review_stage")
        doc_type = data.get("doc_type", "abstract")

        if team_name and review_stage:
            if review_stage not in {"zero", "one", "two", "three"}:
                return JsonResponse({"status": "fail", "message": "Invalid review stage"}, status=400)
            allocation = AllocationResult.objects.filter(
                mentor_name=mentor_name, team_name=team_name
            ).first()
            if not allocation:
                return JsonResponse({"status": "fail", "message": "Team is not assigned to this mentor"}, status=403)
            project_file = ProjectFile.objects.filter(
                team_name=team_name, review_type=review_stage, file_type=doc_type
            ).order_by("-uploaded_at", "-id").first()
        else:
            allocation = AllocationResult.objects.filter(mentor_name=mentor_name).first()
            if not allocation:
                return JsonResponse({"status": "fail", "message": "No allocation found"}, status=404)
            project_file = ProjectFile.objects.filter(
                team_name=allocation.team_name, file_type=doc_type
            ).order_by("-uploaded_at", "-id").first()

        if not project_file:
            return JsonResponse({"status": "fail", "message": "Project file not found"}, status=404)

        annotation = Annotation.objects.create(
            team=project_file,
            page_number=max(1, int(data.get("page", 1))),
            annotation_type=data.get("annotation_type", "highlight"),
            x=float(data.get("x", 0)),
            y=float(data.get("y", 0)),
            width=float(data.get("width", 0)),
            height=float(data.get("height", 0)),
            color=data.get("color", "#FFFF00"),
            selected_text=data.get("selected_text", ""),
            comment=data.get("comment", ""),
            mentor=mentor_name,
        )
        return JsonResponse({"status": "success", "annotation_id": annotation.id, "message": "Annotation saved"})
    except (TypeError, ValueError, json.JSONDecodeError) as e:
        return JsonResponse({"status": "fail", "message": str(e)}, status=400)
    except Exception as e:
        import traceback
        traceback.print_exc()
        return JsonResponse({"status": "fail", "message": str(e)}, status=500)


def get_annotations(request):
    """Return annotations for the exact allocated team/review/document."""
    mentor_name = request.session.get("mentor_name")
    if not mentor_name:
        return JsonResponse({"status": "fail", "message": "Mentor login required"}, status=401)
    doc_type = request.GET.get("doc_type", "abstract")
    team_name = request.GET.get("team_name")
    review_stage = request.GET.get("review_stage")

    if team_name and review_stage:
        if review_stage not in {"zero", "one", "two", "three"}:
            return JsonResponse({"status": "fail", "message": "Invalid review stage"}, status=400)
        if not AllocationResult.objects.filter(mentor_name=mentor_name, team_name=team_name).exists():
            return JsonResponse({"status": "fail", "message": "Team is not assigned to this mentor"}, status=403)
        project_file = ProjectFile.objects.filter(
            team_name=team_name, review_type=review_stage, file_type=doc_type
        ).order_by("-uploaded_at", "-id").first()
    else:
        allocation = AllocationResult.objects.filter(mentor_name=mentor_name).first()
        if not allocation:
            return JsonResponse({"status": "fail", "message": "No allocation"}, status=404)
        project_file = ProjectFile.objects.filter(
            team_name=allocation.team_name, file_type=doc_type
        ).order_by("-uploaded_at", "-id").first()

    if not project_file:
        return JsonResponse({"status": "success", "annotations": [], "count": 0})
    annotations = Annotation.objects.filter(team=project_file, mentor=mentor_name).order_by("page_number", "created_at")
    data = [{
        "id": ann.id, "page": ann.page_number, "annotation_type": ann.annotation_type,
        "x": ann.x, "y": ann.y, "width": ann.width, "height": ann.height,
        "color": ann.color, "selected_text": ann.selected_text, "comment": ann.comment,
        "mentor": ann.mentor, "created_at": ann.created_at.isoformat()
    } for ann in annotations]
    return JsonResponse({"status": "success", "annotations": data, "count": len(data)})


# ─────────────────────────────────────────────
# NEW: API - Delete Annotation
# ─────────────────────────────────────────────
@csrf_exempt
@require_http_methods(["POST"])
def delete_annotation(request):
    """
    Delete a single annotation by ID.
    """
    try:
        data = json.loads(request.body)
        annotation_id = data.get("annotation_id")
        mentor_name = request.session.get("mentor_name")

        if not annotation_id:
            return JsonResponse({"status": "fail", "message": "annotation_id required"}, status=400)

        deleted, _ = Annotation.objects.filter(
            id=annotation_id,
            mentor=mentor_name
        ).delete()

        if deleted:
            return JsonResponse({"status": "success", "message": "Annotation deleted"})
        else:
            return JsonResponse({"status": "fail", "message": "Annotation not found"}, status=404)

    except Exception as e:
        return JsonResponse({"status": "fail", "message": str(e)}, status=500)


# ─────────────────────────────────────────────
# NEW: API - Update Annotation (Comment)
# ─────────────────────────────────────────────
@csrf_exempt
@require_http_methods(["POST"])
def update_annotation(request):
    """
    Update an annotation's comment or color.
    """
    try:
        data = json.loads(request.body)
        annotation_id = data.get("annotation_id")
        mentor_name = request.session.get("mentor_name")

        annotation = Annotation.objects.filter(
            id=annotation_id,
            mentor=mentor_name
        ).first()

        if not annotation:
            return JsonResponse({"status": "fail", "message": "Annotation not found"}, status=404)

        if "comment" in data:
            annotation.comment = data["comment"]
        if "color" in data:
            annotation.color = data["color"]

        annotation.save()

        return JsonResponse({
            "status": "success",
            "message": "Annotation updated"
        })

    except Exception as e:
        return JsonResponse({"status": "fail", "message": str(e)}, status=500)


# ─────────────────────────────────────────────
# OPTIONAL: Export Annotated PDF (Phase 6)
# ─────────────────────────────────────────────
def export_annotated_pdf(request):
    """
    Generate a PDF with annotations burned in.
    Called ONLY when user explicitly clicks 'Download Reviewed PDF'.
    """
    import requests
    from io import BytesIO
    
    mentor_name = request.session.get("mentor_name")
    doc_type = request.GET.get("doc_type", "abstract")
    
    allocation = AllocationResult.objects.filter(mentor_name=mentor_name).first()
    if not allocation:
        return JsonResponse({"status": "fail", "message": "No allocation"}, status=404)

    team_name = allocation.team_name
    
    project_file = ProjectFile.objects.filter(
        team_name=team_name,
        file_type=doc_type
    ).first()

    if not project_file:
        return JsonResponse({"status": "fail", "message": "File not found"}, status=404)

    # Get original PDF
    pdf_response = requests.get(project_file.cloudinary_url, timeout=30)
    if pdf_response.status_code != 200:
        return JsonResponse({"status": "fail", "message": "Could not fetch PDF"}, status=500)

    # Get annotations
    annotations = Annotation.objects.filter(
        team=project_file,
        mentor=mentor_name
    ).order_by('page_number')

    # TODO: Use reportlab or pypdf to overlay annotations on the PDF
    # Placeholder - implement actual PDF generation using reportlab, pypdf, or pdfrw
    
    return JsonResponse({
        "status": "success",
        "message": "Export functionality ready - implement PDF overlay logic",
        "annotations_count": annotations.count()
    })


# ─────────────────────────────────────────────
# KEEP: Rename your OLD zero_review to this for backup
# ─────────────────────────────────────────────
def zero_review_legacy(request):
    """
    BACKUP: Old HTML-conversion zero_review.
    Keep this during transition, remove once PDF.js version is stable.
    """
    # === PASTE YOUR ENTIRE OLD zero_review() CODE HERE ===
    pass


def serve_temp_html(request, team, filename):
    html_path = os.path.join(
        settings.MEDIA_ROOT,
        "temp_html",
        team,
        filename
    )
    if not os.path.exists(html_path):
        raise Http404("HTML file not found")
    return FileResponse(
        open(html_path, "rb"),
        content_type="text/html"
    )


import requests
import subprocess
import re

def zero_base(request):
    print("\n🟢 zero_base CALLED")
    mentor_name = request.session.get("mentor_name")
    username = request.session.get("username")
    print("mentor_name:", mentor_name)
    print("username:", username)
    print("method:", request.method)

    # ==================== POST: SAVE REMARKS ====================
    if request.method == "POST":
        try:
            raw_body = request.body.decode('utf-8')
            data = json.loads(raw_body)
            remarks = data.get("remarks", [])
            deleted = data.get("deleted", [])
            print("Incoming remarks:", len(remarks))
            print("Deleted headings:", len(deleted))

            allocation = _get_mentor_allocation(request, mentor_name)
            if not allocation:
                return JsonResponse({"status": "fail", "message": "Team not found"}, status=404)

            team_name = allocation.team_name
            inserted = updated = deleted_count = 0

            # Handle deletions
            if deleted:
                for heading in deleted:
                    heading = heading.strip()
                    if not heading:
                        continue

                    count, _ = ZerothReviewRemark.objects.filter(
                        team_name=team_name, mentor_name=mentor_name,
                        heading=heading, file_type="pdf"
                    ).delete()
                    if count == 0:
                        count, _ = ZerothReviewRemark.objects.filter(
                            team_name=team_name, mentor_name=mentor_name,
                            heading__icontains=heading[:50], file_type="pdf"
                        ).delete()
                    deleted_count += count

            # Handle saves/updates
            for r in remarks:
                heading = (r.get("heading") or "").strip()
                remark = (r.get("remark") or "").strip()
                color = r.get("color") or "#ffe066"
                coordinates = r.get("coordinates") or {}
                
                print(f"🔥 Processing remark '{heading[:40]}...' with coordinates:", coordinates)
                
                if not heading or not remark:
                    continue

                # Convert coordinates to JSON string
                if isinstance(coordinates, dict):
                    coords_json = json.dumps(coordinates)
                elif isinstance(coordinates, str):
                    coords_json = coordinates
                else:
                    coords_json = "{}"

                obj, created = ZerothReviewRemark.objects.update_or_create(
                    team_name=team_name,
                    mentor_name=mentor_name,
                    heading=heading,
                    file_type="pdf",  # 🔥 BASE PAPER = pdf type
                    defaults={
                        "remark": remark,
                        "color": color,
                        "coordinates": coords_json,
                    },
                )
                print(f"✅ Saved record ID={obj.id}, coords={obj.coordinates[:100] if obj.coordinates else 'EMPTY'}")
                
                if created:
                    inserted += 1
                else:
                    updated += 1

            return JsonResponse({
                "status": "success",
                "inserted": inserted,
                "updated": updated,
                "deleted": deleted_count,
            })

        except Exception as e:
            print("❌ POST ERROR:", e)
            import traceback
            traceback.print_exc()
            return JsonResponse({"status": "fail", "message": str(e)}, status=500)

    # ==================== GET: DISPLAY PAGE ====================
    allocation = _get_mentor_allocation(request, mentor_name)
    if not allocation:
        return render(request, "mentor/review_men/men_doc/zero_paper/zero_base.html")

    team_name = allocation.team_name
    print("Team:", team_name)

    # Load remarks - FILTER BY file_type="pdf" for base paper
    saved_remarks = ZerothReviewRemark.objects.filter(
        team_name=team_name, mentor_name=mentor_name, file_type="pdf"
    ).order_by("id")
    print("🔥 Loaded base paper remarks from DB:", saved_remarks.count())

    # Parse coordinates
    for r in saved_remarks:
        try:
            if r.coordinates and r.coordinates.strip() and r.coordinates != "{}":
                r.parsed_coordinates = json.loads(r.coordinates)
            else:
                r.parsed_coordinates = {}
        except Exception as e:
            print(f"❌ Failed to parse coordinates: {e}")
            r.parsed_coordinates = {}

    # Get PDF URL for base paper (report)
    project_file = ProjectFile.objects.filter(
        team_name=team_name, file_type="pdf"
    ).first()
    
    if not project_file:
        return render(request, "mentor/review_men/men_doc/zero_paper/zero_base.html", {
            "report_available": False
        })

    pdf_url = project_file.cloudinary_url

    return render(
        request,
        "mentor/review_men/men_doc/zero_paper/zero_base.html",
        {
            "mentor_name": mentor_name,
            "username": username,
            "team_name": team_name,
            "pdf_url": pdf_url,
            "saved_remarks": saved_remarks,
            "report_available": True,
        },
    )


def mentor_review_document(request, review_stage, team_name, document_key):
    """Open an uploaded review PDF inside the portal, not as a raw Cloudinary link."""
    mentor_name = request.session.get("mentor_name")
    username = request.session.get("username")
    if not mentor_name:
        return redirect("login")

    stage_map = {
        "zero": "zeroth-review",
        "one": "first-review",
        "two": "second-review",
        "three": "third-review",
    }
    if review_stage not in stage_map:
        raise Http404("Invalid review stage")

    # A mentor may view only a team currently allocated to that mentor.
    allocation = AllocationResult.objects.filter(
        mentor_name=mentor_name,
        team_name=team_name,
    ).first()
    if not allocation:
        raise Http404("This team is not assigned to your account")

    project_file = ProjectFile.objects.filter(
        team_name=team_name,
        review_type=review_stage,
        file_type=document_key,
    ).order_by("-uploaded_at", "-id").first()
    if not project_file or not project_file.cloudinary_url:
        raise Http404("The requested review document was not found")

    # Build the sidebar from this review stage's actual configured requirements.
    # Never point unrelated labels (Review Paper/Base Paper) at the currently open file.
    stage_slug = stage_map[review_stage]
    stage = ReviewStage.objects.filter(slug=stage_slug, is_active=True).first()
    requirements = list(
        ReviewDocumentRequirement.objects.filter(
            stage=stage, is_active=True
        ).order_by("order", "id")
    ) if stage else []
    uploaded_files = {
        item.file_type: item
        for item in ProjectFile.objects.filter(
            team_name=team_name,
            review_type=review_stage,
        ).order_by("uploaded_at", "id")
    }
    review_documents = [
        {
            "key": requirement.key,
            "name": requirement.name,
            "file": uploaded_files.get(requirement.key),
            "available": bool(
                uploaded_files.get(requirement.key)
                and uploaded_files[requirement.key].cloudinary_url
            ),
        }
        for requirement in requirements
    ]

    file_url = project_file.cloudinary_url
    is_pdf = ".pdf" in file_url.lower().split("?")[0]
    saved_remarks = []
    if is_pdf:
        for item in ReviewDocumentRemark.objects.filter(
            team_name=team_name,
            mentor_name=mentor_name,
            review_stage=review_stage,
            document_key=document_key,
        ).order_by("id"):
            try:
                parsed_coordinates = json.loads(item.coordinates or "{}")
            except (TypeError, ValueError):
                parsed_coordinates = {}
            saved_remarks.append({
                "heading": item.heading,
                "remark": item.remark,
                "color": item.color,
                "parsed_coordinates": parsed_coordinates,
                "created_at": item.created_at,
            })
    return render(request, "mentor/review_men/men_doc/review_document_viewer.html", {
        "mentor_name": mentor_name,
        "username": username,
        "team_name": team_name,
        "review_stage": stage_map[review_stage],
        "review_stage_code": review_stage,
        "review_stage_label": stage_map[review_stage].replace("-", " ").title(),
        "document_key": document_key,
        "document_name": next(
            (item["name"] for item in review_documents if item["key"] == document_key),
            document_key.replace("-", " ").replace("_", " ").title(),
        ),
        "review_documents": review_documents,
        "pdf_url": file_url,
        "file_url": file_url,
        "is_pdf": is_pdf,
        "saved_remarks": saved_remarks,
        "back_url": {
            "zero": "zero_men",
            "one": "one_men",
            "two": "two_men",
            "three": "three_men",
        }[review_stage],
    })


@csrf_exempt
@require_POST
def mentor_review_document_save(request, review_stage, team_name, document_key):
    """Persist original-style PDF highlights for a specific dynamic review document."""
    mentor_name = request.session.get("mentor_name")
    if not mentor_name:
        return JsonResponse({"status": "fail", "message": "Mentor login required"}, status=401)
    if review_stage not in {"zero", "one", "two", "three"}:
        return JsonResponse({"status": "fail", "message": "Invalid review stage"}, status=400)
    if not AllocationResult.objects.filter(mentor_name=mentor_name, team_name=team_name).exists():
        return JsonResponse({"status": "fail", "message": "This team is not assigned to your account"}, status=403)
    if not ProjectFile.objects.filter(
        team_name=team_name, review_type=review_stage, file_type=document_key
    ).exists():
        return JsonResponse({"status": "fail", "message": "Review document not found"}, status=404)
    try:
        data = json.loads(request.body or "{}")
        remarks = data.get("remarks", [])
        deleted = data.get("deleted", [])
        if not isinstance(remarks, list) or not isinstance(deleted, list):
            raise ValueError("Invalid annotation payload")
        deleted_count = 0
        for heading in deleted:
            heading = str(heading or "").strip()
            if heading:
                deleted_count += ReviewDocumentRemark.objects.filter(
                    team_name=team_name, mentor_name=mentor_name,
                    review_stage=review_stage, document_key=document_key,
                    heading=heading,
                ).delete()[0]
        inserted = updated = 0
        for item in remarks:
            heading = str(item.get("heading") or "").strip()
            remark = str(item.get("remark") or "").strip()
            if not heading or not remark:
                continue
            coordinates = item.get("coordinates") or {}
            if not isinstance(coordinates, (dict, list)):
                coordinates = {}
            obj, created = ReviewDocumentRemark.objects.update_or_create(
                team_name=team_name,
                mentor_name=mentor_name,
                review_stage=review_stage,
                document_key=document_key,
                heading=heading,
                defaults={
                    "remark": remark,
                    "color": str(item.get("color") or "#ffe066")[:20],
                    "coordinates": json.dumps(coordinates),
                },
            )
            inserted += int(created)
            updated += int(not created)
        return JsonResponse({
            "status": "success", "inserted": inserted,
            "updated": updated, "deleted": deleted_count,
        })
    except (ValueError, TypeError, json.JSONDecodeError) as exc:
        return JsonResponse({"status": "fail", "message": str(exc)}, status=400)
    except Exception as exc:
        import traceback
        traceback.print_exc()
        return JsonResponse({"status": "fail", "message": "Could not save review annotations"}, status=500)



def zero_ppt(request):
    print("\n🟢 zero_ppt CALLED")

    mentor_name = request.session.get("mentor_name")
    username = request.session.get("username")

    print("mentor_name:", mentor_name)
    print("username:", username)

    ppt_url = None
    team_name = None

    # =====================================================
    # 🔹 GET ALLOCATED TEAM (same as zero_review)
    # =====================================================
    allocation = _get_mentor_allocation(request, mentor_name)

    if not allocation:
        print("❌ No team allocated")
        return render(
            request,
            "mentor/review_men/men_doc/zero_paper/zero_ppt.html",
            {
                "mentor_name": mentor_name,
                "username": username,
                "ppt_path": None,
                "team_name": None,
            }
        )

    team_name = allocation.team_name
    print("✔ Team:", team_name)

    # =====================================================
    # 🔥 FETCH PPT FROM ProjectFile (LIKE zero_review)
    # =====================================================
    project_file = ProjectFile.objects.filter(
        team_name=team_name,
        review_type="zero",
        file_type="ppt"
    ).order_by("-uploaded_at", "-id").first()

    if not project_file:
        print("❌ PPT not uploaded in ProjectFile")
        return render(
            request,
            "mentor/review_men/men_doc/zero_paper/zero_ppt.html",
            {
                "mentor_name": mentor_name,
                "username": username,
                "ppt_path": None,
                "team_name": team_name,
            }
        )

    ppt_url = project_file.cloudinary_url
    print("✔ PPT Cloudinary URL:", ppt_url)

    # =====================================================
    # FINAL RENDER
    # =====================================================
    return render(
        request,
        "mentor/review_men/men_doc/zero_paper/zero_ppt.html",
        {
            "mentor_name": mentor_name,
            "username": username,
            "ppt_path": ppt_url,   # 👈 SAME VARIABLE USED IN TEMPLATE
            "team_name": team_name,
        }
    )


def one_ppt(request):
    print("\n🟢 one_ppt CALLED")

    mentor_name = request.session.get("mentor_name")
    username = request.session.get("username")

    print("mentor_name:", mentor_name)
    print("username:", username)

    ppt_url = None
    team_name = None

    # =====================================================
    # 🔹 GET ALLOCATED TEAM (same as zero_ppt)
    # =====================================================
    allocation = _get_mentor_allocation(request, mentor_name)

    if not allocation:
        print("❌ No team allocated")
        return render(
            request,
            "mentor/review_men/men_doc/first_paper/one_ppt.html",
            {
                "mentor_name": mentor_name,
                "username": username,
                "ppt_path": None,
                "team_name": None,
            }
        )

    team_name = allocation.team_name
    print("✔ Team:", team_name)

    # =====================================================
    # 🔥 FETCH PPT FROM ProjectFile (LIKE zero_ppt)
    # =====================================================
    project_file = ProjectFile.objects.filter(
        team_name=team_name,
        review_type="one",  # 👈 IMPORTANT: Review 1
        file_type="ppt"
    ).first()

    if not project_file:
        print("❌ PPT not uploaded in ProjectFile for Review 1")
        return render(
            request,
            "mentor/review_men/men_doc/first_paper/one_ppt.html",
            {
                "mentor_name": mentor_name,
                "username": username,
                "ppt_path": None,
                "team_name": team_name,
            }
        )

    ppt_url = project_file.cloudinary_url
    print("✔ PPT Cloudinary URL for Review 1:", ppt_url)

    # =====================================================
    # FINAL RENDER
    # =====================================================
    return render(
        request,
        "mentor/review_men/men_doc/first_paper/one_ppt.html",
        {
            "mentor_name": mentor_name,
            "username": username,
            "ppt_path": ppt_url,
            "team_name": team_name,
        }
    )


def two_ppt(request):
    print("\n🟢 two_ppt CALLED")

    mentor_name = request.session.get("mentor_name")
    username = request.session.get("username")

    print("mentor_name:", mentor_name)
    print("username:", username)

    ppt_url = None
    team_name = None

    # =====================================================
    # 🔹 GET ALLOCATED TEAM (same as zero_ppt)
    # =====================================================
    allocation = _get_mentor_allocation(request, mentor_name)

    if not allocation:
        print("❌ No team allocated")
        return render(
            request,
            "mentor/review_men/men_doc/second_paper/two_ppt.html",
            {
                "mentor_name": mentor_name,
                "username": username,
                "ppt_path": None,
                "team_name": None,
            }
        )

    team_name = allocation.team_name
    print("✔ Team:", team_name)

    # =====================================================
    # 🔥 FETCH PPT FROM ProjectFile (LIKE zero_ppt)
    # =====================================================
    project_file = ProjectFile.objects.filter(
        team_name=team_name,
        review_type="two",  # 👈 IMPORTANT: Review 2
        file_type="ppt"
    ).first()

    if not project_file:
        print("❌ PPT not uploaded in ProjectFile for Review 2")
        return render(
            request,
            "mentor/review_men/men_doc/second_paper/two_ppt.html",
            {
                "mentor_name": mentor_name,
                "username": username,
                "ppt_path": None,
                "team_name": team_name,
            }
        )

    ppt_url = project_file.cloudinary_url
    print("✔ PPT Cloudinary URL for Review 2:", ppt_url)

    # =====================================================
    # FINAL RENDER
    # =====================================================
    return render(
        request,
        "mentor/review_men/men_doc/second_paper/two_ppt.html",
        {
            "mentor_name": mentor_name,
            "username": username,
            "ppt_path": ppt_url,
            "team_name": team_name,
        }
    )


def three_ppt(request):
    print("\n🟢 three_ppt CALLED")

    mentor_name = request.session.get("mentor_name")
    username = request.session.get("username")

    print("mentor_name:", mentor_name)
    print("username:", username)

    ppt_url = None
    team_name = None

    # =====================================================
    # 🔹 GET ALLOCATED TEAM (same as zero_ppt)
    # =====================================================
    allocation = _get_mentor_allocation(request, mentor_name)

    if not allocation:
        print("❌ No team allocated")
        return render(
            request,
            "mentor/review_men/men_doc/third_paper/three_ppt.html",
            {
                "mentor_name": mentor_name,
                "username": username,
                "ppt_path": None,
                "team_name": None,
            }
        )

    team_name = allocation.team_name
    print("✔ Team:", team_name)

    # =====================================================
    # 🔥 FETCH PPT FROM ProjectFile (LIKE zero_ppt)
    # =====================================================
    project_file = ProjectFile.objects.filter(
        team_name=team_name,
        review_type="three",  # 👈 IMPORTANT: Review 3
        file_type="ppt"
    ).first()

    if not project_file:
        print("❌ PPT not uploaded in ProjectFile for Review 3")
        return render(
            request,
            "mentor/review_men/men_doc/third_paper/three_ppt.html",
            {
                "mentor_name": mentor_name,
                "username": username,
                "ppt_path": None,
                "team_name": team_name,
            }
        )

    ppt_url = project_file.cloudinary_url
    print("✔ PPT Cloudinary URL for Review 3:", ppt_url)

    # =====================================================
    # FINAL RENDER
    # =====================================================
    return render(
        request,
        "mentor/review_men/men_doc/third_paper/three_ppt.html",
        {
            "mentor_name": mentor_name,
            "username": username,
            "ppt_path": ppt_url,
            "team_name": team_name,
        }
    )

def zero_ma(request, team_name):
    team_members = []
    
    # Fetch team object using project_title
    team = Team.objects.filter(project_title=team_name).first()
    if team and team.member_names:
        # Convert comma-separated string to list
        team_members = team.member_names.split(",")

    # Render the zero_ma page for a specific team
    return render(request, 'mentor/review_men/men_ma/zero_ma.html', {
        'team_name': team_name,
        'team_members': team_members
    })

def one_ma(request, team_name):
    team_members = []
    
    # Fetch team object using project_title
    team = Team.objects.filter(project_title=team_name).first()
    if team and team.member_names:
        # Convert comma-separated string to list
        team_members = team.member_names.split(",")

    # Render the Review 1 (mentor assessment) page for a specific team
    return render(request, 'mentor/review_men/men_ma/one_ma.html', {
        'team_name': team_name,
        'team_members': team_members
    })


def two_ma(request, team_name):
    team_members = []
    
    # Fetch team object using project_title
    team = Team.objects.filter(project_title=team_name).first()
    if team and team.member_names:
        # Convert comma-separated string to list
        team_members = team.member_names.split(",")

    # Render the Review 1 (mentor assessment) page for a specific team
    return render(request, 'mentor/review_men/men_ma/two_ma.html', {
        'team_name': team_name,
        'team_members': team_members
    })

def three_ma(request, team_name):
    team_members = []
    
    # Fetch team object using project_title
    team = Team.objects.filter(project_title=team_name).first()
    if team and team.member_names:
        # Convert comma-separated string to list
        team_members = team.member_names.split(",")

    # Render the Review 3 mentor assessment page
    return render(request, 'mentor/review_men/men_ma/three_ma.html', {
        'team_name': team_name,
        'team_members': team_members
    })


def men_ppt(request):
    return render(request, "mentor/review_men/men_doc/first_paper/ppt.html")

def zero_stu(request):
    student_name = request.session.get("student_name")
    print(student_name)
    username = request.session.get("username")
    team = Team.objects.filter(member_names__icontains=student_name).first()
    if not team:
        return JsonResponse({"status": "fail", "message": "Team not found for this student"}, status=404)

    project_title = team.project_title.replace(" ", "_")  # sanitize for filename

    return render(request, "student/review/zero_stu.html", {
        "student_name": student_name,
        "username": username,
        "team_name": project_title,
    })


# ======================================================
# 🔹 REVIEW 1 — STUDENT
# ======================================================
def one_stu(request):
    student_name = request.session.get("student_name")
    print(student_name)
    username = request.session.get("username")
    
    if not student_name:
        return redirect("login")

    team = Team.objects.filter(member_names__icontains=student_name).first()
    if not team:
        return JsonResponse({"status": "fail", "message": "Team not found for this student"}, status=404)

    project_title = team.project_title.replace(" ", "_")  # sanitize for filename

    # 🔁 Check for existing PPT in Cloudinary only (no DB model)
    existing_ppt_url = None
    try:
        # Search in cloudinary folder for existing file
        search_result = cloudinary.Search().expression(
            f"folder:review1_ppt AND filename:{project_title}*"
        ).execute()
        
        if search_result.get("resources"):
            existing_ppt_url = search_result["resources"][0]["secure_url"]
    except Exception as e:
        print(f"Cloudinary search error: {e}")

    if request.method == "POST":
        ppt_file = request.FILES.get("pptFile")

        if not ppt_file:
            return JsonResponse({"status": "fail", "message": "No PPT uploaded"})

        # Upload to Cloudinary directly (no DB storage)
        upload = cloudinary.uploader.upload(
            ppt_file,
            resource_type="raw",
            folder="review1_ppt",
            public_id=f"{project_title}_ppt_{int(time.time())}"  # unique name with timestamp
        )

        return JsonResponse({
            "status": "success",
            "ppt_url": upload["secure_url"]
        })

    # Simple render like zero_stu - no complex DB queries
    return render(request, "student/review/1_stu.html", {
        "student_name": student_name,
        "username": username,
        "team_name": project_title,
        "ppt_url": existing_ppt_url,  # Pass URL directly, not DB object
    })

# ======================================================
# 🔹 REVIEW 2 — STUDENT
# ======================================================
def two_stu(request):
    student_name = request.session.get("student_name")
    print(student_name)
    username = request.session.get("username")
    
    if not student_name:
        return redirect("login")

    team = Team.objects.filter(member_names__icontains=student_name).first()
    if not team:
        return JsonResponse({"status": "fail", "message": "Team not found for this student"}, status=404)

    project_title = team.project_title.replace(" ", "_")  # sanitize for filename

    # 🔁 Check for existing PPT in Cloudinary only (no DB model)
    existing_ppt_url = None
    try:
        # Search in cloudinary folder for existing file
        search_result = cloudinary.Search().expression(
            f"folder:review2_ppt AND filename:{project_title}*"
        ).execute()
        
        if search_result.get("resources"):
            existing_ppt_url = search_result["resources"][0]["secure_url"]
    except Exception as e:
        print(f"Cloudinary search error: {e}")

    if request.method == "POST":
        ppt_file = request.FILES.get("pptFile")

        if not ppt_file:
            return JsonResponse({"status": "fail", "message": "No PPT uploaded"})

        # Upload to Cloudinary directly (no DB storage)
        upload = cloudinary.uploader.upload(
            ppt_file,
            resource_type="raw",
            folder="review2_ppt",
            public_id=f"{project_title}_ppt_{int(time.time())}"  # unique name with timestamp
        )

        return JsonResponse({
            "status": "success",
            "ppt_url": upload["secure_url"]
        })

    # Simple render like zero_stu - no complex DB queries
    return render(request, "student/review/2_stu.html", {
        "student_name": student_name,
        "username": username,
        "team_name": project_title,
        "ppt_url": existing_ppt_url,  # Pass URL directly, not DB object
    })

# ======================================================
# 🔹 REVIEW 3 — STUDENT
# ======================================================
def three_stu(request):
    student_name = request.session.get("student_name")
    print(student_name)
    username = request.session.get("username")
    
    if not student_name:
        return redirect("login")

    team = Team.objects.filter(member_names__icontains=student_name).first()
    if not team:
        return JsonResponse({"status": "fail", "message": "Team not found for this student"}, status=404)

    project_title = team.project_title.replace(" ", "_")  # sanitize for filename

    # 🔁 Check for existing PPT in Cloudinary only (no DB model)
    existing_ppt_url = None
    try:
        # Search in cloudinary folder for existing file
        search_result = cloudinary.Search().expression(
            f"folder:review3_ppt AND filename:{project_title}*"
        ).execute()
        
        if search_result.get("resources"):
            existing_ppt_url = search_result["resources"][0]["secure_url"]
    except Exception as e:
        print(f"Cloudinary search error: {e}")

    if request.method == "POST":
        ppt_file = request.FILES.get("pptFile")

        if not ppt_file:
            return JsonResponse({"status": "fail", "message": "No PPT uploaded"})

        # Upload to Cloudinary directly (no DB storage)
        upload = cloudinary.uploader.upload(
            ppt_file,
            resource_type="raw",
            folder="review3_ppt",
            public_id=f"{project_title}_ppt_{int(time.time())}"  # unique name with timestamp
        )

        return JsonResponse({
            "status": "success",
            "ppt_url": upload["secure_url"]
        })

    # Simple render like zero_stu - no complex DB queries
    return render(request, "student/review/3_stu.html", {
        "student_name": student_name,
        "username": username,
        "team_name": project_title,
        "ppt_url": existing_ppt_url,  # Pass URL directly, not DB object
    })

def _mentor_name_key(name):
    """Normalize honorifics/punctuation and token order, but retain every name initial."""
    import re
    ignored = {"dr", "doctor", "mr", "mrs", "ms", "miss", "prof", "professor"}
    parts = re.findall(r"[a-z0-9]+", (name or "").casefold())
    parts = [part for part in parts if part not in ignored]
    return tuple(sorted(parts))


def _find_mentor_by_normalized_name(name):
    key = _mentor_name_key(name)
    if not key:
        return None
    matches = [mentor for mentor in Mentor.objects.all().only("id", "username", "name")
               if _mentor_name_key(mentor.name) == key]
    if len(matches) > 1:
        raise ValueError("Multiple mentor records already match this name. Please resolve the existing duplicates first.")
    return matches[0] if matches else None


@require_http_methods(["GET", "POST"])
def mentor_list(request):
    coordinator_id = request.session.get("coordinator_id")
    if not coordinator_id:
        return redirect("login")

    if request.method == "POST":
        action = request.POST.get("action")
        if action == "bulk_delete":
            selected_usernames = list(dict.fromkeys(request.POST.getlist("selected_usernames")))
            if not selected_usernames:
                messages.error(request, "Select at least one mentor to delete.")
            else:
                with transaction.atomic():
                    selected_mentors = list(Mentor.objects.filter(username__in=selected_usernames))
                    mentor_names = [mentor.name for mentor in selected_mentors]
                    AllocationResult.objects.filter(mentor_name__in=mentor_names).delete()
                    Mentor_Login.objects.filter(username__in=selected_usernames).delete()
                    Mentor.objects.filter(username__in=selected_usernames).delete()
                messages.success(request, f"Deleted {len(selected_mentors)} selected mentor(s). Related allocations were cleared.")
        elif action == "add":
            name = request.POST.get("name", "").strip()
            username = request.POST.get("username", "").strip()
            if not name:
                messages.error(request, "Mentor name is required.")
            else:
                try:
                    duplicate = _find_mentor_by_normalized_name(name)
                    if duplicate:
                        messages.error(request, f"{duplicate.name} already exists (username {duplicate.username}). Use Existing Data to update this mentor instead.")
                    elif username and (Mentor.objects.filter(username=username).exists() or Mentor_Login.objects.filter(username=username).exists()):
                        messages.error(request, "That username is already in use.")
                    else:
                        if not username:
                            numbers = []
                            for value in Mentor.objects.values_list("username", flat=True):
                                try:
                                    if int(value) >= 10001: numbers.append(int(value))
                                except (TypeError, ValueError): pass
                            username = str(max(numbers, default=10000) + 1)
                            while Mentor.objects.filter(username=username).exists() or Mentor_Login.objects.filter(username=username).exists():
                                username = str(int(username) + 1)
                        domain = request.POST.get("primary_domain", "").strip()
                        exp = request.POST.get("experience", "0").strip() or "0"
                        alt = request.POST.get("alternative_domains", "").strip()
                        Mentor.objects.create(username=username, name=name, primary_domain=domain, experience=max(0, int(float(exp))), alternative_domains=alt or None)
                        Mentor_Login.objects.create(username=username, name=name, password=username)
                        messages.success(request, f"Mentor {name} added successfully. Username and default password: {username}.")
                except (ValueError, TypeError) as exc:
                    messages.error(request, str(exc) or "Enter a valid experience value.")
        elif action == "update":
            username = request.POST.get("username", "").strip()
            mentor = get_object_or_404(Mentor, username=username)
            name = request.POST.get("name", "").strip()
            duplicate = _find_mentor_by_normalized_name(name)
            if not name:
                messages.error(request, "Mentor name is required.")
            elif duplicate and duplicate.username != username:
                messages.error(request, f"This name matches {duplicate.name} ({duplicate.username}).")
            else:
                old_name = mentor.name
                mentor.name = name
                mentor.primary_domain = request.POST.get("primary_domain", "").strip()
                mentor.alternative_domains = request.POST.get("alternative_domains", "").strip() or None
                mentor.experience = max(0, int(float(request.POST.get("experience", "0") or "0")))
                mentor.save()
                Mentor_Login.objects.filter(username=username).update(name=name)
                AllocationResult.objects.filter(mentor_name=old_name).update(mentor_name=name)
                messages.success(request, f"{name} updated successfully.")
        elif action == "delete":
            username = request.POST.get("username", "").strip()
            mentor = get_object_or_404(Mentor, username=username)
            with transaction.atomic():
                AllocationResult.objects.filter(mentor_name=mentor.name).delete()
                Mentor_Login.objects.filter(username=username).delete()
                mentor.delete()
            messages.success(request, f"{mentor.name} was deleted. Related mentor allocations were cleared.")
        return redirect("men_list")

    mentors = Mentor.objects.all().order_by("name")
    return render(request, "coordinator/men_list.html", {"mentors": mentors})

    mentors = Mentor.objects.all()
    return render(request, "coordinator/men_list.html", {"mentors": mentors})


@require_http_methods(["GET", "POST"])
def team_list(request):
    if request.method == "POST":
        if request.POST.get("action") == "bulk_delete":
            selected_ids = list(dict.fromkeys(request.POST.getlist("selected_team_ids")))
            if not selected_ids:
                messages.error(request, "Select at least one team to delete.")
                return redirect("team_list")
            with transaction.atomic():
                selected_teams = list(Team.objects.filter(id__in=selected_ids))
                team_titles = [team.project_title for team in selected_teams]
                ProjectFile.objects.filter(team_name__in=team_titles).delete()
                ProjectRemarks.objects.filter(team_name__in=team_titles).delete()
                ZerothReviewRemark.objects.filter(team_name__in=team_titles).delete()
                FirstReviewRemark.objects.filter(team_name__in=team_titles).delete()
                SecondReviewRemark.objects.filter(team_name__in=team_titles).delete()
                ThirdReviewRemark.objects.filter(team_name__in=team_titles).delete()
                AllocationResult.objects.filter(team_name__in=team_titles).delete()
                Team.objects.filter(id__in=selected_ids).delete()
            messages.success(request, f"Deleted {len(selected_teams)} selected team(s) and their related review/allocation records.")
            return redirect("team_list")

        approved_ids = request.POST.getlist('approved_ids')
        modified_ids = request.POST.getlist('modified_ids')
        
        approved_count = 0
        modified_count = 0
        
        # Approve teams
        for team_id in approved_ids:
            team = Team.objects.get(id=team_id)
            team.status = 'approved'
            team.needs_update_problem = False
            team.needs_update_domain = False
            team.needs_update_members = False
            team.needs_update_class = False
            team.modification_reason = ''
            team.save()
            approved_count += 1
        
        # Handle modifications - clear only selected fields, save ticks and reason
        for team_id in modified_ids:
            team = Team.objects.get(id=team_id)
            fields_json = request.POST.get(f'modify_fields_{team_id}', '[]')
            fields = json.loads(fields_json)
            reason = request.POST.get(f'modify_reason_{team_id}', '')
            
            # Reset all flags first
            team.needs_update_problem = False
            team.needs_update_domain = False
            team.needs_update_members = False
            team.needs_update_class = False
            
            # Set only selected fields
            # Keep the current team information visible to students. The flags
            # communicate which fields need attention without erasing saved data.
            if 'problem_statement' in fields:
                team.needs_update_problem = True

            if 'domain' in fields:
                team.needs_update_domain = True

            if 'team_members' in fields:
                team.needs_update_members = True

            if 'class_section' in fields:
                team.needs_update_class = True
            
            team.modification_reason = reason
            team.status = 'pending_update'
            team.save()
            modified_count += 1
        
        return JsonResponse({
            'success': True,
            'approved_count': approved_count,
            'modified_count': modified_count
        })
    
    teams = Team.objects.all().order_by('-created_at')
    
    # Count stats
    approved_count = teams.filter(status='approved').count()
    pending_count = teams.filter(status='pending').count()
    modify_count = teams.filter(status='pending_update').count()
    
    return render(request, 'coordinator/team_list.html', {
        'teams': teams,
        'approved_count': approved_count,
        'pending_count': pending_count,
        'modify_count': modify_count,
    })



def coordinator_modify_teams(request):
    """Dedicated coordinator module for directly editing an existing team."""
    if not request.session.get("coordinator_id"):
        return redirect("login")
    teams = Team.objects.all().order_by("project_title", "id")
    return render(request, "coordinator/modify_teams.html", {"teams": teams})


@require_http_methods(["GET", "POST"])
def coordinator_edit_team(request, team_id):
    """Edit project title, domain and roster without routing through student Create Team."""
    if not request.session.get("coordinator_id"):
        return redirect("login")

    team = get_object_or_404(Team, id=team_id)
    member_ids = [part.strip() for part in re.split(r"[,;|\n\r]+", team.members or "") if part.strip()]
    form_project_title = team.project_title or ""
    form_domain = team.domain or ""
    form_student_class = team.student_class or ""
    member_ids_text = "\n".join(member_ids)
    if request.method == "POST":
        project_title = request.POST.get("project_title", "").strip()
        domain = request.POST.get("domain", "").strip()
        student_class = request.POST.get("student_class", "").strip()
        submitted_members = request.POST.get("members", "")
        form_project_title = project_title
        form_domain = domain
        form_student_class = student_class
        member_ids_text = submitted_members
        new_member_ids = [part.strip() for part in re.split(r"[,;|\n\r]+", submitted_members) if part.strip()]
        new_member_ids = list(dict.fromkeys(new_member_ids))
        roster_changed = new_member_ids != member_ids

        errors = []
        if not project_title:
            errors.append("Project title is required.")
        if not domain:
            errors.append("Domain is required.")
        if not student_class:
            errors.append("Class / section is required.")
        if len(student_class) > 50:
            errors.append("Class / section must be 50 characters or fewer.")
        if roster_changed and len(new_member_ids) not in (3, 4):
            errors.append("A team must contain 3 or 4 members.")

        duplicate_title = Team.objects.filter(project_title__iexact=project_title).exclude(id=team.id).exists() if project_title else False
        if duplicate_title:
            errors.append("Another team already uses this project title.")

        students_by_id = {}
        if roster_changed:
            students_by_id = {student.student_id: student for student in Student.objects.filter(student_id__in=new_member_ids)}
            missing_ids = [sid for sid in new_member_ids if sid not in students_by_id]
            if missing_ids:
                errors.append("Student registration number(s) not found: " + ", ".join(missing_ids))

            # Prevent a student from being assigned to two different teams.
            if new_member_ids:
                requested = {sid.casefold() for sid in new_member_ids}
                conflicts = []
                for other in Team.objects.exclude(id=team.id).only("members"):
                    other_ids = [part.strip() for part in re.split(r"[,;|\n\r]+", other.members or "") if part.strip()]
                    conflicts.extend(sid for sid in other_ids if sid.casefold() in requested)
                if conflicts:
                    errors.append("These students already belong to another team: " + ", ".join(sorted(set(conflicts))))

        if errors:
            if request.headers.get("X-Requested-With") == "XMLHttpRequest":
                return JsonResponse({"status": "error", "errors": errors}, status=400)
            for error in errors:
                messages.error(request, error)
        else:
            old_title = team.project_title
            names = [students_by_id[sid].name for sid in new_member_ids] if roster_changed else None
            with transaction.atomic():
                team.project_title = project_title
                team.domain = domain.upper()
                team.student_class = student_class
                if roster_changed:
                    team.members = ",".join(new_member_ids)
                    team.member_names = ",".join(names)
                    if team.leader_id not in new_member_ids:
                        team.leader_id = new_member_ids[0]
                team.needs_update_problem = False
                team.needs_update_domain = False
                team.needs_update_members = False
                team.modification_reason = ""
                team.save()

                # Keep title-based review, upload and allocation records connected
                # when a coordinator renames a project.
                if old_title and old_title != project_title:
                    for model in (ProjectFile, ProjectDocument, ProjectRemarks, ZerothReviewRemark, FirstReviewRemark, SecondReviewRemark, ThirdReviewRemark, AllocationResult):
                        model.objects.filter(team_name=old_title).update(team_name=project_title)
                    ApprovedTeam.objects.filter(project_title=old_title).update(project_title=project_title)
                    ModifyRequest.objects.filter(project_title=old_title).update(project_title=project_title)

            if request.headers.get("X-Requested-With") == "XMLHttpRequest":
                return JsonResponse({
                    "status": "success",
                    "message": "Team details updated successfully.",
                    "team_id": team.id,
                    "project_title": team.project_title,
                    "domain": team.domain,
                    "student_class": team.student_class,
                    "members": team.members,
                    "member_names": team.member_names,
                })
            messages.success(request, "Team details updated successfully.")
            return redirect("team_list")

    return render(request, "coordinator/edit_team_details.html", {
        "team": team,
        "form_project_title": form_project_title,
        "form_domain": form_domain,
        "form_student_class": form_student_class,
        "member_ids_text": member_ids_text,
    })

def student_update_team(request):
    """
    Call this from student side after they update their team.
    Changes status from 'pending_update' to 'updated' to notify coordinator.
    """
    if request.method == "POST":
        try:
            body = request.body.decode("utf-8")
            data = json.loads(body) if body else {}
            team_id = data.get('team_id')
            
            team = get_object_or_404(Team, id=team_id)
            
            # Check if all requested updates are done
            all_updated = True
            if team.needs_update_problem and not team.project_title:
                all_updated = False
            if team.needs_update_domain and not team.domain:
                all_updated = False
            if team.needs_update_members and len(team.members.split(',')) < 2:
                all_updated = False
            
            if all_updated:
                team.status = 'updated'  # Notify coordinator that student has updated
                team.save()
                return JsonResponse({
                    'status': 'success',
                    'message': 'Team updated. Coordinator will be notified.'
                })
            
            return JsonResponse({
                'status': 'error',
                'message': 'Please complete all requested updates.'
            })
            
        except Exception as e:
            return JsonResponse({'status': 'error', 'message': str(e)})
    
    return JsonResponse({'status': 'error', 'message': 'Invalid request'})


def approve_team(request, team_id):
    """Direct approve from popup or other views"""
    team = get_object_or_404(Team, id=team_id)
    team.status = 'approved'
    team.needs_update_problem = False
    team.needs_update_domain = False
    team.needs_update_members = False
    team.needs_update_class = False
    team.modification_reason = ''
    team.save()
    
    messages.success(request, f"'{team.project_title}' approved successfully!")
    return redirect("team_list")

def modify_team(request, project_title):
    if request.method == "POST":
        change_type = request.POST.get("change_type")
        print("Modify triggered:", request.POST)

        team = get_object_or_404(Team, project_title=project_title)

        # 🧹 Step 1: Remove from Approved list if exists
        ApprovedTeam.objects.filter(project_title=project_title).delete()

        # 🧹 Step 2: Remove old modify request (avoid duplicates)
        ModifyRequest.objects.filter(project_title=project_title).delete()

        # 🧩 Step 3: Add new modify request
        ModifyRequest.objects.create(
            project_title=team.project_title,
            student_class=team.student_class,
            domain=team.domain,
            members=team.members,
            member_names=team.member_names,
            change_type=change_type
        )

        if request.headers.get("X-Requested-With") == "XMLHttpRequest":
            return JsonResponse({"status": "success"})

        messages.success(request, f"Modification request for '{team.project_title}' ({change_type}) added successfully!")
        return redirect("team_list")



import cloudinary.uploader


from allocation.models import ZerothReviewRemark
from allocation.models import ProjectFile, Team


# ============================================
# 🔹 Helper Function: Upload to Cloudinary
# ============================================
from allocation.models import Team, ProjectFile, ZerothReviewRemark,FirstReviewRemark,SecondReviewRemark,ThirdReviewRemark
import cloudinary

# -----------------------------
# Helper: Upload to Cloudinary
# -----------------------------
def upload_to_cloudinary(file_obj, file_type, folder_name):
    try:
        print(f"DEBUG: Uploading {file_type} to Cloudinary...")
        result = cloudinary.uploader.upload(
            file_obj,
            resource_type="auto",       # Supports PDF, PPT, etc.

            folder=f"project_portal/Upload_docs/Zero_Review/{folder_name}",
            public_id=f"{folder_name}_{file_type}",
            overwrite=True,
            use_filename=True,
            unique_filename=False,
            access_mode="public"        # Ensure public access
        )
        file_url = result.get("secure_url")
        print(f"DEBUG: Uploaded {file_type} URL → {file_url}")
        return file_url
    except Exception as e:
        print(f"❌ Cloudinary upload failed for {file_type}: {e}")
        return None

def upload_to_cloudinary1(file_obj, file_type, folder_name):
    try:
        print(f"DEBUG: Uploading {file_type} to Cloudinary for Review 1...")
        result = cloudinary.uploader.upload(
            file_obj,
            resource_type="auto",       # Supports PDF, PPT, etc.

            folder=f"project_portal/Upload_docs/First_Review/{folder_name}",  # Changed to Review_1
            public_id=f"{folder_name}_{file_type}_review1",  # Added review1 identifier
            overwrite=True,
            use_filename=True,
            unique_filename=False,
            access_mode="public"        # Ensure public access
        )
        file_url = result.get("secure_url")
        print(f"DEBUG: Uploaded {file_type} URL for Review 1 → {file_url}")
        return file_url
    except Exception as e:
        print(f"❌ Cloudinary upload failed for {file_type} in Review 1: {e}")
        return None

def upload_to_cloudinary2(file_obj, file_type, folder_name):
    try:
        print(f"DEBUG: Uploading {file_type} to Cloudinary for Review 2...")
        result = cloudinary.uploader.upload(
            file_obj,
            resource_type="auto",       # Supports PDF, PPT, etc.

            folder=f"project_portal/Upload_docs/Second_Review/{folder_name}",  # Changed to Second_Review
            public_id=f"{folder_name}_{file_type}_review2",  # Added review2 identifier
            overwrite=True,
            use_filename=True,
            unique_filename=False,
            access_mode="public"        # Ensure public access
        )
        file_url = result.get("secure_url")
        print(f"DEBUG: Uploaded {file_type} URL for Review 2 → {file_url}")
        return file_url
    except Exception as e:
        print(f"❌ Cloudinary upload failed for {file_type} in Review 2: {e}")
        return None

def upload_to_cloudinary3(file_obj, file_type, folder_name):
    try:
        print(f"DEBUG: Uploading {file_type} to Cloudinary for Review 3...")
        result = cloudinary.uploader.upload(
            file_obj,
            resource_type="auto",       # Supports PDF, PPT, etc.

            folder=f"project_portal/Upload_docs/Third_Review/{folder_name}",  # Changed to Third_Review
            public_id=f"{folder_name}_{file_type}_review3",  # Added review3 identifier
            overwrite=True,
            use_filename=True,
            unique_filename=False,
            access_mode="public"        # Ensure public access
        )
        file_url = result.get("secure_url")
        print(f"DEBUG: Uploaded {file_type} URL for Review 3 → {file_url}")
        return file_url
    except Exception as e:
        print(f"❌ Cloudinary upload failed for {file_type} in Review 3: {e}")
        return None
# -----------------------------
# View: Student Upload (Zero Review)
# -----------------------------
from .models import Team, ProjectFile, ZerothReviewRemark, ProjectRemarks


# Dynamic review uploads shared by all student review stages.

def student_review_pdf(request, review_stage, document_key):
    """Same-origin PDF stream for PDF.js, avoiding Cloudinary browser CORS restrictions."""
    student_name = request.session.get("student_name")
    if not student_name:
        return redirect("login")

    stage_codes = {
        "zero": "zero",
        "one": "one",
        "two": "two",
        "three": "three",
    }
    if review_stage not in stage_codes:
        raise Http404("Invalid review stage")

    team = Team.objects.filter(member_names__icontains=student_name).first()
    if not team:
        raise Http404("Student team not found")

    project_file = ProjectFile.objects.filter(
        team_name=team.project_title,
        review_type=stage_codes[review_stage],
        file_type=document_key,
    ).order_by("-uploaded_at", "-id").first()
    if not project_file or not project_file.cloudinary_url:
        raise Http404("Review document not found")

    # Match the original student implementation: fetch annotated PDFs by
    # team and stage, then resolve by ProjectFile relation or legacy file_type.
    # Older saved rows may have no original_file FK.
    source_url = project_file.cloudinary_url
    if request.GET.get("version") == "highlighted":
        legacy_stage_codes = {
            "zero": ("zero", "zeroth"),
            "one": ("one", "first"),
            "two": ("two", "second"),
            "three": ("three", "third"),
        }
        saved_reviews = list(ProjectRemarks.objects.filter(
            team_name=team.project_title,
            review_type__in=legacy_stage_codes[review_stage],
        ).select_related("original_file").order_by("-updated_at", "-id"))
        saved_review = next(
            (item for item in saved_reviews
             if item.original_file_id and item.original_file_id == project_file.id),
            None,
        )
        if saved_review is None:
            saved_review = next(
                (item for item in saved_reviews if item.file_type == document_key),
                None,
            )
        # Legacy records sometimes used a generic file_type such as "ppt".
        # Use a sole saved row only when there is no ambiguity.
        if saved_review is None and len(saved_reviews) == 1:
            saved_review = saved_reviews[0]
        if saved_review and saved_review.cloudinary_url:
            source_url = saved_review.cloudinary_url

    try:
        remote = urlopen(URLRequest(
            source_url,
            headers={"User-Agent": "ProjectPortal-PDF-Viewer/1.0"}
        ), timeout=25)
    except Exception:
        raise Http404("The stored PDF could not be retrieved")

    content_type = remote.headers.get("Content-Type", "application/pdf")
    if "pdf" not in content_type.lower() and not source_url.lower().split("?")[0].endswith(".pdf"):
        remote.close()
        raise Http404("The selected document is not a PDF")

    def stream_pdf():
        try:
            while True:
                chunk = remote.read(64 * 1024)
                if not chunk:
                    break
                yield chunk
        finally:
            remote.close()

    response = StreamingHttpResponse(stream_pdf(), content_type="application/pdf")
    content_length = remote.headers.get("Content-Length")
    if content_length:
        response["Content-Length"] = content_length
    response["Content-Disposition"] = 'inline; filename="review-document.pdf"'
    response["Cache-Control"] = "private, max-age=300"
    response["X-Content-Type-Options"] = "nosniff"
    return response



def _attach_legacy_highlighted_pdfs(documents, highlighted_pdfs):
    """Bridge original ProjectRemarks file labels to dynamic document keys."""
    if not documents or not highlighted_pdfs:
        return documents
    def norm(value):
        return "".join(ch for ch in str(value or "").lower() if ch.isalnum())
    for document in documents:
        candidates = [document.get("key", ""), document.get("name", "")]
        for candidate in candidates:
            candidate_norm = norm(candidate)
            for old_key, info in highlighted_pdfs.items():
                old_norm = norm(old_key)
                if candidate_norm and (candidate_norm == old_norm or
                                       candidate_norm in old_norm or old_norm in candidate_norm):
                    if isinstance(info, dict) and info.get("url"):
                        document["highlighted_direct_url"] = info["url"]
                        document["highlighted_preview_url"] = info["url"]
                    break
            if document.get("highlighted_direct_url"):
                break
    annotated = [v for v in highlighted_pdfs.values()
                 if isinstance(v, dict) and v.get("url")]
    uploaded = [d for d in documents if d.get("uploaded_url")]
    unresolved = [d for d in uploaded if not d.get("highlighted_direct_url")]
    if len(annotated) == 1 and len(uploaded) == 1 and len(unresolved) == 1:
        unresolved[0]["highlighted_direct_url"] = annotated[0]["url"]
        unresolved[0]["highlighted_preview_url"] = annotated[0]["url"]
    return documents


def _dynamic_student_review_upload(request, team_title, stage_slug, review_type, team=None):
    stage = ReviewStage.objects.filter(slug=stage_slug, is_active=True).first()
    requirements = list(ReviewDocumentRequirement.objects.filter(
        stage=stage, is_active=True
    ).order_by("order", "id")) if stage else []
    existing = {
        item.file_type: item
        for item in ProjectFile.objects.filter(team_name=team_title, review_type=review_type)
    }

    # Re-upload permission is tied to the review stage named in the mentor's
    # existing modification_reason field. A request for one stage must not
    # unlock uploads in the other three stages.
    stage_markers = {
        "zeroth-review": "[REUPLOAD REQUESTED",
        "first-review": "[FIRST REVIEW REUPLOAD REQUESTED",
        "second-review": "[SECOND REVIEW REUPLOAD REQUESTED",
        "third-review": "[THIRD REVIEW REUPLOAD REQUESTED",
    }
    reason = str(getattr(team, "modification_reason", "") or "")
    marker = stage_markers.get(stage_slug, "")
    # The mentor request may be stored with whitespace or an explanatory
    # prefix before the stage marker. Match the exact stage marker anywhere
    # in the reason, while still requiring the team's re-upload flag. This
    # keeps a request for one review stage from unlocking another stage.
    reupload_flag = bool(
        team and (
            getattr(team, "needs_update_problem", False)
            or getattr(team, "reupload_allowed", False)
        )
    )
    reupload_allowed = bool(
        reupload_flag and marker and marker.upper() in reason.upper()
    )

    if request.method == "POST":
        if not requirements:
            return JsonResponse({"status": "error", "message": "No active document requirements are configured for this review."}, status=400)
        uploaded, errors = {}, []
        safe_team_name = "".join(
            char if char.isalnum() or char in "-_" else "_"
            for char in str(team_title)
        )[:80]
        for requirement in requirements:
            file_obj = request.FILES.get("document_" + requirement.key)
            if not file_obj:
                continue
            if requirement.key in existing and not reupload_allowed:
                errors.append(
                    f"{requirement.name} is already uploaded. Your mentor must request a re-upload before it can be replaced."
                )
                continue
            extension = file_obj.name.rsplit(".", 1)[-1].lower() if "." in file_obj.name else ""
            allowed = [v.strip().lower().lstrip(".") for v in requirement.allowed_extensions.split(",") if v.strip()]
            if allowed and extension not in allowed:
                errors.append(f"{requirement.name}: unsupported .{extension or 'unknown'} file.")
                continue
            if file_obj.size > 20 * 1024 * 1024:
                errors.append(f"{requirement.name}: file exceeds 20 MB.")
                continue
            try:
                result = cloudinary.uploader.upload(file_obj, resource_type="auto",
                    folder=f"project_portal/Upload_docs/{stage.slug}/{safe_team_name}",
                    public_id=f"{requirement.key[:20]}_{review_type}_{safe_team_name}",
                    overwrite=True, unique_filename=False, access_mode="public")
                url = result.get("secure_url")
                if not url:
                    raise ValueError("Cloudinary did not return a secure URL.")
                ProjectFile.objects.update_or_create(team_name=team_title, review_type=review_type,
                    file_type=requirement.key, defaults={"cloudinary_url": url})
                uploaded[requirement.key] = url
            except Exception as exc:
                errors.append(f"{requirement.name}: upload failed ({str(exc)[:160]}).")
        if errors:
            return JsonResponse({"status": "error", "message": " ".join(errors), "files": uploaded}, status=400)
        if not uploaded:
            return JsonResponse({"status": "error", "message": "Choose at least one document to upload."}, status=400)

        # One mentor request unlocks one batch upload. The student can select
        # every requested replacement in the same submission.
        if reupload_allowed and team:
            team.needs_update_problem = False
            team.status = "pending"
            team.modification_reason = ""
            team.reupload_allowed = False
            team.reupload_reason = ""
            team.save(update_fields=[
                "needs_update_problem", "status", "modification_reason",
                "reupload_allowed", "reupload_reason",
            ])
        return JsonResponse({"status": "success", "message": "Review documents uploaded successfully.", "files": uploaded})

    documents = []
    for req in requirements:
        current_file = existing.get(req.key)
        remarks = []
        for item in ReviewDocumentRemark.objects.filter(
            team_name=team_title, review_stage=review_type, document_key=req.key
        ).order_by("id"):
            try:
                coordinates = json.loads(item.coordinates or "{}")
            except (TypeError, ValueError):
                coordinates = {}
            remarks.append({
                "heading": item.heading,
                "remark": item.remark,
                "color": item.color,
                "coordinates": coordinates,
                "created_at": item.created_at,
                "mentor_name": item.mentor_name,
            })
        # Backwards-compatible with the original student page: older
        # ProjectRemarks rows may not have an original_file foreign key.
        saved_annotated = None
        if current_file:
            legacy_stage_codes = {
                "zero": ("zero", "zeroth", "zeroth-review", "review0", "0"),
                "one": ("one", "first", "first-review", "review1", "1"),
                "two": ("two", "second", "second-review", "review2", "2"),
                "three": ("three", "third", "third-review", "review3", "3"),
            }
            saved_reviews = list(ProjectRemarks.objects.filter(
                team_name=team_title,
                review_type__in=legacy_stage_codes.get(review_type, (review_type,)),
            ).select_related("original_file").order_by("-updated_at", "-id"))
            saved_annotated = next(
                (item for item in saved_reviews
                 if item.original_file_id and item.original_file_id == current_file.id),
                None,
            )
            if saved_annotated is None:
                saved_annotated = next(
                    (item for item in saved_reviews if item.file_type == req.key),
                    None,
                )
            # The original reviewer did not always populate original_file and
            # used short file labels ("ppt"/"report"). If only one source file
            # is uploaded for this team/stage, the newest saved annotated PDF
            # is unambiguous even when older duplicate ProjectRemarks rows exist.
            if saved_annotated is None and len(existing) == 1 and saved_reviews:
                saved_annotated = saved_reviews[0]
        documents.append({
            "name": req.name,
            "key": req.key,
            "required": req.is_required,
            "allowed_extensions": req.allowed_extensions,
            "uploaded_url": getattr(current_file, "cloudinary_url", ""),
            "preview_url": reverse("student_review_pdf", kwargs={"review_stage": review_type, "document_key": req.key}) if current_file and current_file.cloudinary_url else "",
            "highlighted_preview_url": (reverse("student_review_pdf", kwargs={"review_stage": review_type, "document_key": req.key}) + "?version=highlighted") if saved_annotated and saved_annotated.cloudinary_url else "",
            # Embed the original Cloudinary PDF URL in an iframe for the flattened
            # mentor-reviewed PDF. Browser PDF viewers allow iframe navigation
            # without PDF.js cross-origin fetch restrictions.
            "highlighted_direct_url": saved_annotated.cloudinary_url if saved_annotated and saved_annotated.cloudinary_url else "",
            "is_pdf": bool(current_file and str(current_file.cloudinary_url).lower().split("?")[0].endswith(".pdf")),
            "upload_allowed": not current_file or reupload_allowed,
            "reupload_requested": reupload_allowed,
            "remarks": remarks,
        })
    return documents

def zero_ma1(request):
    # ---------------------------
    # 1️⃣ Get Student Session
    # ---------------------------
    student_name = request.session.get("student_name")
    username = request.session.get("username")
    print("DEBUG: Student session →", student_name, username)

    if not student_name:
        return redirect("login")

    # ---------------------------
    # 2️⃣ Find Student Team
    # ---------------------------
    team = Team.objects.filter(member_names__icontains=student_name).first()
    if not team:
        return render(request, "student/review/zero_ma.html", {
            "student_name": student_name,
            "username": username,
            "error": "Team not found"
        })

    team_title = team.project_title
    dynamic_review_documents = _dynamic_student_review_upload(request, team_title, "zeroth-review", "zero", team=team)
    if isinstance(dynamic_review_documents, JsonResponse):
        return dynamic_review_documents

    folder_name = team_title.replace(" ", "_")
    print("DEBUG: Found team →", team_title)

    # ---------------------------
    # 3️⃣ Handle POST → Upload Files
    # ---------------------------
    if request.method == "POST":
        # 🔥 Check if re-upload is allowed (mentor requested using existing fields)
        reupload_allowed = team.needs_update_problem if team else False
        
        ppt_file = request.FILES.get("pptFile")
        pdf_file = request.FILES.get("pdfFile")
        abstract_file = request.FILES.get("abstractFile")
        print("DEBUG: Files received →", ppt_file, pdf_file, abstract_file)

        uploaded = {}

        # 🔥 If re-upload allowed, clear existing files first and reset flags
        if reupload_allowed:
            ProjectFile.objects.filter(team_name=team_title, review_type="zero").delete()
            # Reset using EXISTING fields only
            team.needs_update_problem = False
            team.status = 'pending'
            team.modification_reason = ''
            team.save()
            print("DEBUG: Cleared existing files for re-upload, reset team flags")

        if ppt_file:
            uploaded["ppt"] = upload_to_cloudinary(ppt_file, "PPT", folder_name)

        if pdf_file:
            uploaded["pdf"] = upload_to_cloudinary(pdf_file, "Report", folder_name)

        if abstract_file:
            uploaded["abstract"] = upload_to_cloudinary(abstract_file, "Abstract", folder_name)

        print("DEBUG: Uploaded files dict →", uploaded)

        # ---------------------------
        # 4️⃣ Update ProjectFile Table
        # ---------------------------
        for ftype, url in uploaded.items():
            if url:
                obj, created = ProjectFile.objects.update_or_create(
                    team_name=team_title,
                    review_type="zero",
                    file_type=ftype,
                    defaults={"cloudinary_url": url}
                )
                print(f"DEBUG: ProjectFile {'created' if created else 'updated'} → {ftype}: {url}")

        return JsonResponse({
            "status": "success",
            "message": "Files uploaded to Cloudinary",
            "files": uploaded,
            "reupload": reupload_allowed
        })

    # ---------------------------
    # 5️⃣ GET → Fetch already uploaded files
    # ---------------------------
    uploaded_files = {}
    files_qs = ProjectFile.objects.filter(team_name=team_title, review_type="zero")
    for f in files_qs:
        uploaded_files[f.file_type] = f.cloudinary_url
    print("DEBUG: Uploaded files fetched →", uploaded_files)

    # ---------------------------
    # 6️⃣ Get Zeroth Review Remarks (GROUPED BY FILE TYPE)
    # ---------------------------
    remarks_by_type = {
        "abstract": [],
        "pdf": [],
        "ppt": []
    }
    
    remarks_qs = ZerothReviewRemark.objects.filter(team_name=team_title).order_by("created_at")
    
    for r in remarks_qs:
        # 🔥 PARSE COORDINATES for frontend rendering
        parsed_coords = {}
        try:
            if r.coordinates and r.coordinates.strip() and r.coordinates != "{}":
                if isinstance(r.coordinates, str):
                    parsed_coords = json.loads(r.coordinates)
                elif isinstance(r.coordinates, dict):
                    parsed_coords = r.coordinates
        except Exception as e:
            print(f"❌ Failed to parse coordinates: {e}")
            parsed_coords = {}
        
        remark_data = {
            "heading": r.heading,
            "remark": r.remark,
            "color": r.color,
            "created_at": r.created_at,
            "mentor_name": r.mentor_name,
            "coordinates": parsed_coords,  # 🔥 Pass parsed coordinates to template
        }
        
        # Determine file type
        file_type = getattr(r, 'file_type', 'abstract')
        if file_type in remarks_by_type:
            remarks_by_type[file_type].append(remark_data)
        else:
            remarks_by_type["abstract"].append(remark_data)
    
    print("DEBUG: Remarks fetched →", {k: len(v) for k, v in remarks_by_type.items()})

    # ---------------------------
    # 7️⃣ Get Highlighted PDFs from ProjectRemarks
    # ---------------------------
    highlighted_pdfs = {}
    
    remarks_files_qs = ProjectRemarks.objects.filter(
        team_name=team_title,
        review_type="zero"
    ).select_related('original_file')
    
    for remark_file in remarks_files_qs:
        # Prefer the linked original ProjectFile key. Older rows may store
        # legacy labels such as "ppt", while the dynamic student tabs use
        # the coordinator requirement key (for example "coding-report").
        file_type = (
            remark_file.original_file.file_type
            if remark_file.original_file_id and remark_file.original_file
            else remark_file.file_type
        )
        highlighted_pdfs[file_type] = {
            "url": remark_file.cloudinary_url,
            "mentor_name": remark_file.mentor_name,
            "updated_at": remark_file.updated_at if hasattr(remark_file, 'updated_at') else None,
            "original_file_type": file_type
        }
    
    print("DEBUG: Highlighted PDFs fetched →", highlighted_pdfs)
    dynamic_review_documents = _attach_legacy_highlighted_pdfs(
        dynamic_review_documents, highlighted_pdfs
    )

    # ---------------------------
    # 8️⃣ Final Render
    # ---------------------------
    return render(request, "student/review/zero_ma.html", {
        "student_name": student_name,
        "username": username,
        "team_name": team_title,
        "team": team,  # 🔥 Pass full team object for reupload checks
        "uploaded_files": uploaded_files,
        "dynamic_review_documents": dynamic_review_documents,
        "upload_enabled": any(item.get("upload_allowed") for item in dynamic_review_documents),
        "reupload_allowed": any(item.get("reupload_requested") for item in dynamic_review_documents),
        "remarks_by_type": remarks_by_type,
        "highlighted_pdfs": highlighted_pdfs,
    })
# ============================================
# 🔹 Student Zero Review File Upload View
# ============================================
def one_ma1(request):
    # ---------------------------
    # 1️⃣ Get Student Session
    # ---------------------------
    student_name = request.session.get("student_name")
    username = request.session.get("username")
    print("DEBUG: Student session →", student_name, username)

    if not student_name:
        return redirect("login")

    # ---------------------------
    # 2️⃣ Find Student Team
    # ---------------------------
    team = Team.objects.filter(member_names__icontains=student_name).first()
    if not team:
        return render(request, "student/review/1_ma.html", {
            "student_name": student_name,
            "username": username,
            "error": "Team not found"
        })

    team_title = team.project_title
    dynamic_review_documents = _dynamic_student_review_upload(request, team_title, "first-review", "one", team=team)
    if isinstance(dynamic_review_documents, JsonResponse):
        return dynamic_review_documents

    folder_name = team_title.replace(" ", "_")
    print("DEBUG: Found team →", team_title)

    # ---------------------------
    # 3️⃣ Handle POST → Upload PPT Only
    # ---------------------------
    if request.method == "POST":
        ppt_file = request.FILES.get("pptFile")
        print("DEBUG: File received →", ppt_file)

        uploaded = {}

        if ppt_file:
            uploaded["ppt"] = upload_to_cloudinary1(ppt_file, "PPT", folder_name)

        print("DEBUG: Uploaded file →", uploaded)

        # ---------------------------
        # 4️⃣ Update ProjectFile Table (Review 1)
        # ---------------------------
        for ftype, url in uploaded.items():
            if url:
                obj, created = ProjectFile.objects.update_or_create(
                    team_name=team_title,
                    review_type="one",  # Changed from "zero" to "one"
                    file_type=ftype,
                    defaults={"cloudinary_url": url}
                )
                print(f"DEBUG: ProjectFile {'created' if created else 'updated'} → {ftype}: {url}")

        return JsonResponse({
            "status": "success",
            "message": "PPT uploaded to Cloudinary",
            "files": uploaded
        })

    # ---------------------------
    # 5️⃣ GET → Fetch already uploaded PPT
    # ---------------------------
    uploaded_files = {}
    files_qs = ProjectFile.objects.filter(team_name=team_title, review_type="one")  # Changed to "one"
    for f in files_qs:
        uploaded_files[f.file_type] = f.cloudinary_url
    print("DEBUG: Uploaded files fetched →", uploaded_files)

    # ---------------------------
    # 6️⃣ Get First Review Remarks (GROUPED BY FILE TYPE)
    # ---------------------------
    remarks_by_type = {
        "ppt": []  # Only PPT for review 1
    }
    
    # Fetch all remarks for this team (Review 1)
    remarks_qs = FirstReviewRemark.objects.filter(team_name=team_title).order_by("created_at")  # Use FirstReviewRemark model
    
    for r in remarks_qs:
        remark_data = {
            "heading": r.heading,
            "remark": r.remark,
            "color": r.color,
            "created_at": r.created_at,
            "mentor_name": r.mentor_name if hasattr(r, 'mentor_name') else None
        }
        
        # Determine file type
        if hasattr(r, 'file_type') and r.file_type:
            if r.file_type in remarks_by_type:
                remarks_by_type[r.file_type].append(remark_data)
            else:
                remarks_by_type["ppt"].append(remark_data)
        else:
            # Default to PPT for review 1
            remarks_by_type["ppt"].append(remark_data)
    
    print("DEBUG: Remarks fetched →", {k: len(v) for k, v in remarks_by_type.items()})

    # ---------------------------
    # 7️⃣ Get Highlighted PPTs from ProjectRemarks (Review 1)
    # ---------------------------
    highlighted_pdfs = {}
    
    remarks_files_qs = ProjectRemarks.objects.filter(
        team_name=team_title,
        review_type="one"  # Changed to "one"
    ).select_related('original_file')
    
    for remark_file in remarks_files_qs:
        # Prefer the linked original ProjectFile key. Older rows may store
        # legacy labels such as "ppt", while the dynamic student tabs use
        # the coordinator requirement key (for example "coding-report").
        file_type = (
            remark_file.original_file.file_type
            if remark_file.original_file_id and remark_file.original_file
            else remark_file.file_type
        )
        highlighted_pdfs[file_type] = {
            "url": remark_file.cloudinary_url,
            "mentor_name": remark_file.mentor_name,
            "updated_at": remark_file.updated_at if hasattr(remark_file, 'updated_at') else None,
            "original_file_type": file_type
        }
    
    print("DEBUG: Highlighted files fetched →", highlighted_pdfs)
    dynamic_review_documents = _attach_legacy_highlighted_pdfs(
        dynamic_review_documents, highlighted_pdfs
    )

    # ---------------------------
    # 8️⃣ Final Render
    # ---------------------------
    return render(request, "student/review/1_ma.html", {
        "student_name": student_name,
        "username": username,
        "team_name": team_title,
        "uploaded_files": uploaded_files,
        "dynamic_review_documents": dynamic_review_documents,
        "upload_enabled": any(item.get("upload_allowed") for item in dynamic_review_documents),
        "reupload_allowed": any(item.get("reupload_requested") for item in dynamic_review_documents),
        "remarks_by_type": remarks_by_type,
        "highlighted_pdfs": highlighted_pdfs,
    })

def two_ma1(request):
    # ---------------------------
    # 1️⃣ Get Student Session
    # ---------------------------
    student_name = request.session.get("student_name")
    username = request.session.get("username")
    print("DEBUG: Student session →", student_name, username)

    if not student_name:
        return redirect("login")

    # ---------------------------
    # 2️⃣ Find Student Team
    # ---------------------------
    team = Team.objects.filter(member_names__icontains=student_name).first()
    if not team:
        return render(request, "student/review/2_ma.html", {
            "student_name": student_name,
            "username": username,
            "error": "Team not found"
        })

    team_title = team.project_title
    dynamic_review_documents = _dynamic_student_review_upload(request, team_title, "second-review", "two", team=team)
    if isinstance(dynamic_review_documents, JsonResponse):
        return dynamic_review_documents

    folder_name = team_title.replace(" ", "_")
    print("DEBUG: Found team →", team_title)

    # ---------------------------
    # 3️⃣ Handle POST → Upload PPT Only
    # ---------------------------
    if request.method == "POST":
        ppt_file = request.FILES.get("pptFile")
        print("DEBUG: File received →", ppt_file)

        uploaded = {}

        if ppt_file:
            uploaded["ppt"] = upload_to_cloudinary2(ppt_file, "PPT", folder_name)

        print("DEBUG: Uploaded file →", uploaded)

        # ---------------------------
        # 4️⃣ Update ProjectFile Table (Review 2)
        # ---------------------------
        for ftype, url in uploaded.items():
            if url:
                obj, created = ProjectFile.objects.update_or_create(
                    team_name=team_title,
                    review_type="two",  # Changed to "two"
                    file_type=ftype,
                    defaults={"cloudinary_url": url}
                )
                print(f"DEBUG: ProjectFile {'created' if created else 'updated'} → {ftype}: {url}")

        return JsonResponse({
            "status": "success",
            "message": "PPT uploaded to Cloudinary",
            "files": uploaded
        })

    # ---------------------------
    # 5️⃣ GET → Fetch already uploaded PPT
    # ---------------------------
    uploaded_files = {}
    files_qs = ProjectFile.objects.filter(team_name=team_title, review_type="two")  # Changed to "two"
    for f in files_qs:
        uploaded_files[f.file_type] = f.cloudinary_url
    print("DEBUG: Uploaded files fetched →", uploaded_files)

    # ---------------------------
    # 6️⃣ Get Second Review Remarks (GROUPED BY FILE TYPE)
    # ---------------------------
    remarks_by_type = {
        "ppt": []  # Only PPT for review 2
    }
    
    # Fetch all remarks for this team (Review 2)
    remarks_qs = SecondReviewRemark.objects.filter(team_name=team_title).order_by("created_at")  # Use SecondReviewRemark model
    
    for r in remarks_qs:
        remark_data = {
            "heading": r.heading,
            "remark": r.remark,
            "color": r.color,
            "created_at": r.created_at,
            "mentor_name": r.mentor_name if hasattr(r, 'mentor_name') else None
        }
        
        # Determine file type
        if hasattr(r, 'file_type') and r.file_type:
            if r.file_type in remarks_by_type:
                remarks_by_type[r.file_type].append(remark_data)
            else:
                remarks_by_type["ppt"].append(remark_data)
        else:
            # Default to PPT for review 2
            remarks_by_type["ppt"].append(remark_data)
    
    print("DEBUG: Remarks fetched →", {k: len(v) for k, v in remarks_by_type.items()})

    # ---------------------------
    # 7️⃣ Get Highlighted PPTs from ProjectRemarks (Review 2)
    # ---------------------------
    highlighted_pdfs = {}
    
    remarks_files_qs = ProjectRemarks.objects.filter(
        team_name=team_title,
        review_type="two"  # Changed to "two"
    ).select_related('original_file')
    
    for remark_file in remarks_files_qs:
        # Prefer the linked original ProjectFile key. Older rows may store
        # legacy labels such as "ppt", while the dynamic student tabs use
        # the coordinator requirement key (for example "coding-report").
        file_type = (
            remark_file.original_file.file_type
            if remark_file.original_file_id and remark_file.original_file
            else remark_file.file_type
        )
        highlighted_pdfs[file_type] = {
            "url": remark_file.cloudinary_url,
            "mentor_name": remark_file.mentor_name,
            "updated_at": remark_file.updated_at if hasattr(remark_file, 'updated_at') else None,
            "original_file_type": file_type
        }
    
    print("DEBUG: Highlighted files fetched →", highlighted_pdfs)
    dynamic_review_documents = _attach_legacy_highlighted_pdfs(
        dynamic_review_documents, highlighted_pdfs
    )

    # ---------------------------
    # 8️⃣ Final Render
    # ---------------------------
    return render(request, "student/review/2_ma.html", {
        "student_name": student_name,
        "username": username,
        "team_name": team_title,
        "uploaded_files": uploaded_files,
        "dynamic_review_documents": dynamic_review_documents,
        "upload_enabled": any(item.get("upload_allowed") for item in dynamic_review_documents),
        "reupload_allowed": any(item.get("reupload_requested") for item in dynamic_review_documents),
        "remarks_by_type": remarks_by_type,
        "highlighted_pdfs": highlighted_pdfs,
    })

def three_ma1(request):
    # ---------------------------
    # 1️⃣ Get Student Session
    # ---------------------------
    student_name = request.session.get("student_name")
    username = request.session.get("username")
    print("DEBUG: Student session →", student_name, username)

    if not student_name:
        return redirect("login")

    # ---------------------------
    # 2️⃣ Find Student Team
    # ---------------------------
    team = Team.objects.filter(member_names__icontains=student_name).first()
    if not team:
        return render(request, "student/review/3_ma.html", {
            "student_name": student_name,
            "username": username,
            "error": "Team not found"
        })

    team_title = team.project_title
    dynamic_review_documents = _dynamic_student_review_upload(request, team_title, "third-review", "three", team=team)
    if isinstance(dynamic_review_documents, JsonResponse):
        return dynamic_review_documents

    folder_name = team_title.replace(" ", "_")
    print("DEBUG: Found team →", team_title)

    # ---------------------------
    # 3️⃣ Handle POST → Upload PPT Only
    # ---------------------------
    if request.method == "POST":
        ppt_file = request.FILES.get("pptFile")
        print("DEBUG: File received →", ppt_file)

        uploaded = {}

        if ppt_file:
            uploaded["ppt"] = upload_to_cloudinary3(ppt_file, "PPT", folder_name)

        print("DEBUG: Uploaded file →", uploaded)

        # ---------------------------
        # 4️⃣ Update ProjectFile Table (Review 3)
        # ---------------------------
        for ftype, url in uploaded.items():
            if url:
                obj, created = ProjectFile.objects.update_or_create(
                    team_name=team_title,
                    review_type="three",  # Changed to "three"
                    file_type=ftype,
                    defaults={"cloudinary_url": url}
                )
                print(f"DEBUG: ProjectFile {'created' if created else 'updated'} → {ftype}: {url}")

        return JsonResponse({
            "status": "success",
            "message": "PPT uploaded to Cloudinary",
            "files": uploaded
        })

    # ---------------------------
    # 5️⃣ GET → Fetch already uploaded PPT
    # ---------------------------
    uploaded_files = {}
    files_qs = ProjectFile.objects.filter(team_name=team_title, review_type="three")  # Changed to "three"
    for f in files_qs:
        uploaded_files[f.file_type] = f.cloudinary_url
    print("DEBUG: Uploaded files fetched →", uploaded_files)

    # ---------------------------
    # 6️⃣ Get Third Review Remarks (GROUPED BY FILE TYPE)
    # ---------------------------
    remarks_by_type = {
        "ppt": []  # Only PPT for review 3
    }
    
    # Fetch all remarks for this team (Review 3)
    remarks_qs = ThirdReviewRemark.objects.filter(team_name=team_title).order_by("created_at")  # Use ThirdReviewRemark model
    
    for r in remarks_qs:
        remark_data = {
            "heading": r.heading,
            "remark": r.remark,
            "color": r.color,
            "created_at": r.created_at,
            "mentor_name": r.mentor_name if hasattr(r, 'mentor_name') else None
        }
        
        # Determine file type
        if hasattr(r, 'file_type') and r.file_type:
            if r.file_type in remarks_by_type:
                remarks_by_type[r.file_type].append(remark_data)
            else:
                remarks_by_type["ppt"].append(remark_data)
        else:
            # Default to PPT for review 3
            remarks_by_type["ppt"].append(remark_data)
    
    print("DEBUG: Remarks fetched →", {k: len(v) for k, v in remarks_by_type.items()})

    # ---------------------------
    # 7️⃣ Get Highlighted PPTs from ProjectRemarks (Review 3)
    # ---------------------------
    highlighted_pdfs = {}
    
    remarks_files_qs = ProjectRemarks.objects.filter(
        team_name=team_title,
        review_type="three"  # Changed to "three"
    ).select_related('original_file')
    
    for remark_file in remarks_files_qs:
        # Prefer the linked original ProjectFile key. Older rows may store
        # legacy labels such as "ppt", while the dynamic student tabs use
        # the coordinator requirement key (for example "coding-report").
        file_type = (
            remark_file.original_file.file_type
            if remark_file.original_file_id and remark_file.original_file
            else remark_file.file_type
        )
        highlighted_pdfs[file_type] = {
            "url": remark_file.cloudinary_url,
            "mentor_name": remark_file.mentor_name,
            "updated_at": remark_file.updated_at if hasattr(remark_file, 'updated_at') else None,
            "original_file_type": file_type
        }
    
    print("DEBUG: Highlighted files fetched →", highlighted_pdfs)
    dynamic_review_documents = _attach_legacy_highlighted_pdfs(
        dynamic_review_documents, highlighted_pdfs
    )

    # ---------------------------
    # 8️⃣ Final Render
    # ---------------------------
    return render(request, "student/review/3_ma.html", {
        "student_name": student_name,
        "username": username,
        "team_name": team_title,
        "uploaded_files": uploaded_files,
        "dynamic_review_documents": dynamic_review_documents,
        "upload_enabled": any(item.get("upload_allowed") for item in dynamic_review_documents),
        "reupload_allowed": any(item.get("reupload_requested") for item in dynamic_review_documents),
        "remarks_by_type": remarks_by_type,
        "highlighted_pdfs": highlighted_pdfs,
    })

from .models import ZerothReviewRemark, AllocationResult

def save_zeroth_remark(request):
    """
    Save remarks for a specific file type (abstract/pdf/ppt).
    Each remark is tied to a specific file type and will only show 
    when that file type is viewed.
    """
    print("🔥 save_zeroth_remark CALLED")

    if request.method != "POST":
        return JsonResponse({"status": "fail", "message": "Invalid request"})

    mentor_name = request.session.get("mentor_name")
    print("Mentor:", mentor_name)

    allocation = AllocationResult.objects.filter(
        mentor_name=mentor_name
    ).first()

    if not allocation:
        print("❌ No allocation found")
        return JsonResponse({"status": "fail", "message": "No team allocated"})

    team_name = allocation.team_name
    print("Team:", team_name)

    try:
        data = json.loads(request.body)
        remarks = data.get("remarks", [])
        deleted = data.get("deleted", [])
        
        file_type = data.get("file_type", "abstract")
        print(f"🔥 Received file_type from frontend: '{file_type}'")
        
        if file_type not in ["abstract", "pdf", "ppt"]:
            print(f"⚠️ Invalid file_type '{file_type}', using 'abstract'")
            file_type = "abstract"
            
        print("File type:", file_type)
        print("Remarks count:", len(remarks))
        print("Deleted count:", len(deleted))
        
    except Exception as e:
        print("❌ JSON error:", e)
        return JsonResponse({"status": "fail", "message": "Invalid JSON"})

    inserted = 0
    updated = 0
    deleted_count = 0

    # Handle deletions
    if deleted:
        for heading in deleted:
            heading = heading.strip()
            if not heading:
                continue
                
            print(f"🗑️ Deleting: '{heading}' for {file_type}")
            
            deleted_count += ZerothReviewRemark.objects.filter(
                team_name=team_name,
                mentor_name=mentor_name,
                heading=heading,
                file_type=file_type
            ).delete()[0]

    # Handle upserts
    for r in remarks:
        heading = (r.get("heading") or "").strip()
        remark = (r.get("remark") or "").strip()
        color = r.get("color") or "#ffe066"
        
        # 🔥 CRITICAL FIX: Extract coordinates from payload
        coordinates = r.get("coordinates") or {}
        print(f"🔥 Raw coordinates from frontend: {coordinates}")

        if not heading or not remark:
            continue

        # 🔥 CRITICAL FIX: Convert coordinates dict to JSON string for TextField
        if isinstance(coordinates, dict):
            coords_json = json.dumps(coordinates)
        elif isinstance(coordinates, str):
            coords_json = coordinates
        else:
            coords_json = "{}"
        
        print(f"💾 Saving: '{heading}' for {file_type}")
        print(f"🔥 Coordinates JSON (first 100 chars): {coords_json[:100]}")

        obj, created = ZerothReviewRemark.objects.update_or_create(
            team_name=team_name,
            mentor_name=mentor_name,
            heading=heading,
            file_type=file_type,
            defaults={
                "remark": remark,
                "color": color,
                "coordinates": coords_json,  # 🔥 FIXED: Now saving coordinates!
            }
        )

        print(f"✅ Saved record ID={obj.id}, coordinates in DB={obj.coordinates[:100] if obj.coordinates else 'EMPTY'}")

        if created:
            inserted += 1
        else:
            updated += 1

    print(f"✅ Done for {file_type}: {inserted} new, {updated} updated, {deleted_count} deleted")
    
    return JsonResponse({
        "status": "success",
        "file_type": file_type,
        "inserted": inserted,
        "updated": updated,
        "deleted": deleted_count
    })



from allocation.models import ZerothReviewRemark, AllocationResult

from datetime import datetime
from docx import Document
from docx.shared import Pt
from docx.enum.text import WD_ALIGN_PARAGRAPH
from io import BytesIO

@csrf_exempt
def save_zeroth_evaluation(request):
    if request.method != "POST":
        return JsonResponse({"status": "fail", "message": "Invalid request"})

    try:
        data = json.loads(request.body)
        team_name = data.get("team_name")
        evaluations = data.get("evaluations", {})
        
        print(f"Received team_name: {team_name}")
        print(f"Received evaluations: {evaluations}")
        
        doc = generate_zero_review_docx_from_template(team_name, evaluations)
        
        buffer = BytesIO()
        doc.save(buffer)
        buffer.seek(0)
        
        safe_name = team_name.replace(" ", "_")
        filename = f"{safe_name}_ZerothReview.docx"
        
        response = HttpResponse(
            buffer.getvalue(),
            content_type='application/vnd.openxmlformats-officedocument.wordprocessingml.document'
        )
        response['Content-Disposition'] = f'attachment; filename="{filename}"'
        return response
        
    except Exception as e:
        print(f"❌ Error: {e}")
        import traceback
        traceback.print_exc()
        return JsonResponse({"status": "fail", "message": str(e)})


def get_cell_text(cell):
    return cell.text.strip()


def set_cell_text(cell, text, bold=False, size=None):
    cell.text = ""
    p = cell.paragraphs[0]
    run = p.add_run(str(text))
    if bold:
        run.bold = True
    if size:
        run.font.size = Pt(size)
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    return p


def generate_zero_review_docx_from_template(team_name, evaluations):
    template_path = os.path.join(settings.BASE_DIR, 'static', 'zeroth_review_mark.docx')
    if not os.path.exists(template_path):
        template_path = os.path.join(settings.BASE_DIR, 'allocation', 'static', 'zeroth_review_mark.docx')
    if not os.path.exists(template_path):
        template_path = os.path.join(settings.BASE_DIR, 'mentor', 'static', 'zeroth_review_mark.docx')
    if not os.path.exists(template_path):
        raise FileNotFoundError(f"Template not found at: {template_path}")
    
    doc = Document(template_path)
    
    # Extract members from evaluations and sort to maintain order
    members = []
    for key in evaluations.keys():
        members.append(key.replace('team_member-', ''))
    members.sort()
    
    print(f"Members: {members}")
    print(f"Evaluations: {evaluations}")
    
    criteria_order = ["concept", "literature", "impact", "planning", "methodology", "presentation"]
    criteria_labels = [
        "Project Concept & Topic Selection(20)",
        "Literature Review & Background Research (10)",
        "Relevance & Impact of Project Outcome (20)",
        "Project Planning & Timeline (20)",
        "Methodology & Approach (20)",
        "Presentation & Clarity (10)"
    ]
    
    safe_name = team_name.replace(" ", "_")
    title_text = f"{safe_name}_ZerothReview"
    today = datetime.now().strftime("%d/%m/%Y")
    
    # === STEP 1: Fill paragraphs ===
    title_inserted = False
    for i, para in enumerate(doc.paragraphs):
        text = para.text.strip()
        
        # Insert title after "ZEROTH REVIEW" paragraph
        if not title_inserted and "ZEROTH REVIEW" in text.upper():
            new_p = doc.add_paragraph(title_text)
            new_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            new_p.runs[0].bold = True
            new_p.runs[0].font.size = Pt(14)
            para._element.addnext(new_p._element)
            title_inserted = True
        
        # Fill Date
        if text.startswith("Date:"):
            para.clear()
            para.add_run("Date: ").bold = True
            para.add_run(today)
        
        # Fill Project Title
        if text.startswith("Project Title:"):
            para.clear()
            para.add_run("Project Title: ").bold = True
            para.add_run(team_name)
    
    # === STEP 2: Fill Table 0 - TEAM MEMBERS ===
    table0 = doc.tables[0]
    for m_idx, member in enumerate(members):
        row_idx = m_idx + 2  # Skip merged header row 0 and header row 1
        if row_idx < len(table0.rows):
            row = table0.rows[row_idx]
            set_cell_text(row.cells[0], str(m_idx + 1))  # S.NO.
            if len(row.cells) > 3:
                set_cell_text(row.cells[3], member)  # STUDENT NAME
    
    # === STEP 3: Fill Table 1 - MARKS TABLE ===
    table1 = doc.tables[1]
    
    # Find data start row
    data_start_row = -1
    for r_idx, row in enumerate(table1.rows):
        first_text = get_cell_text(row.cells[0]).strip()
        if "Project Concept" in first_text:
            data_start_row = r_idx
            break
    
    if data_start_row == -1:
        data_start_row = 5
    
    print(f"Data starts at row {data_start_row}")
    
    criteria_idx = 0
    for r_idx in range(data_start_row, len(table1.rows)):
        row = table1.rows[r_idx]
        first_cell_text = get_cell_text(row.cells[0]).strip()
        
        print(f"Row {r_idx}: '{first_cell_text}' | cells: {len(row.cells)}")
        
        if not first_cell_text:
            continue
        
        # TOTAL row
        if "TOTAL" in first_cell_text.upper():
            print(f"Found TOTAL row")
            for m_idx, member in enumerate(members):
                member_key = f"team_member-{member}"
                marks_list = evaluations.get(member_key, [])
                total = sum(int(m) if str(m).isdigit() else 0 for m in marks_list)
                print(f"  Member {member} total: {total}")
                
                # Try columns 4,5,6,7 first
                col_idx = 4 + m_idx
                if col_idx < len(row.cells):
                    set_cell_text(row.cells[col_idx], total, bold=True)
                else:
                    # Fallback: find first empty cell after column 1
                    for c in range(2, len(row.cells)):
                        if get_cell_text(row.cells[c]) == "":
                            set_cell_text(row.cells[c], total, bold=True)
                            break
            break
        
        # Match criteria
        matched_idx = -1
        for c_idx, label in enumerate(criteria_labels):
            if label.lower() in first_cell_text.lower():
                matched_idx = c_idx
                break
        
        if matched_idx == -1:
            partial_map = {
                "concept": ["concept", "topic selection", "aim"],
                "literature": ["literature", "background", "knowledge about existing"],
                "impact": ["relevance", "impact", "problem identification"],
                "planning": ["planning", "timeline", "technical design"],
                "methodology": ["methodology", "approach", "organization of the presentation"],
                "presentation": ["presentation", "clarity", "estimate of the proposed"]
            }
            for c_idx, criteria_key in enumerate(criteria_order):
                for keyword in partial_map.get(criteria_key, []):
                    if keyword in first_cell_text.lower():
                        matched_idx = c_idx
                        break
                if matched_idx != -1:
                    break
        
        if matched_idx != -1:
            print(f"  Matched criteria idx {matched_idx}")
            
            for m_idx, member in enumerate(members):
                member_key = f"team_member-{member}"
                marks_list = evaluations.get(member_key, [])
                mark = marks_list[matched_idx] if matched_idx < len(marks_list) else "0"
                print(f"    Member {member} ({member_key}): mark={mark}")
                
                col_idx = 4 + m_idx
                if col_idx < len(row.cells):
                    set_cell_text(row.cells[col_idx], mark)
            
            # Fill max marks
            max_marks = [20, 10, 20, 20, 20, 10][matched_idx]
            if len(row.cells) > 2:
                set_cell_text(row.cells[2], max_marks)
            
            criteria_idx += 1
    
    return doc

def save_first_remark(request):
    """
    Save remarks for PPT in First Review.
    """
    print("🔥 save_first_remark CALLED")

    if request.method != "POST":
        return JsonResponse({"status": "fail", "message": "Invalid request"})

    mentor_name = request.session.get("mentor_name")
    print("Mentor:", mentor_name)

    allocation = AllocationResult.objects.filter(
        mentor_name=mentor_name
    ).first()

    if not allocation:
        print("❌ No allocation found")
        return JsonResponse({"status": "fail", "message": "No team allocated"})

    team_name = allocation.team_name
    print("Team:", team_name)

    try:
        data = json.loads(request.body)
        remarks = data.get("remarks", [])
        deleted = data.get("deleted", [])
        
        # FIXED: Only PPT for first review
        file_type = "ppt"
            
        print("File type:", file_type)
        print("Remarks count:", len(remarks))
        print("Deleted count:", len(deleted))
        
    except Exception as e:
        print("❌ JSON error:", e)
        return JsonResponse({"status": "fail", "message": "Invalid JSON"})

    inserted = 0
    updated = 0
    deleted_count = 0

    # Handle deletions
    if deleted:
        for heading in deleted:
            heading = heading.strip()
            if not heading:
                continue
                
            print(f"🗑️ Deleting: '{heading}' for {file_type}")
            
            deleted_count += FirstReviewRemark.objects.filter(
                team_name=team_name,
                mentor_name=mentor_name,
                heading=heading,
                file_type=file_type
            ).delete()[0]

    # Handle upserts
    for r in remarks:
        heading = (r.get("heading") or "").strip()
        remark = (r.get("remark") or "").strip()
        color = r.get("color") or "#ffe066"
        slide_number = r.get("slideNumber") or None

        if not heading or not remark:
            continue

        print(f"💾 Saving: '{heading}' for {file_type}")

        obj, created = FirstReviewRemark.objects.update_or_create(
            team_name=team_name,
            mentor_name=mentor_name,
            heading=heading,
            file_type=file_type,
            defaults={
                "remark": remark,
                "color": color,
            }
        )

        if created:
            inserted += 1
        else:
            updated += 1

    print(f"✅ Done for First Review {file_type}: {inserted} new, {updated} updated, {deleted_count} deleted")
    
    return JsonResponse({
        "status": "success",
        "file_type": file_type,
        "inserted": inserted,
        "updated": updated,
        "deleted": deleted_count
    })


def save_second_remark(request):
    """
    Save remarks for PPT in Second Review.
    """
    print("🔥 save_second_remark CALLED")

    if request.method != "POST":
        return JsonResponse({"status": "fail", "message": "Invalid request"})

    mentor_name = request.session.get("mentor_name")
    print("Mentor:", mentor_name)

    allocation = AllocationResult.objects.filter(
        mentor_name=mentor_name
    ).first()

    if not allocation:
        print("❌ No allocation found")
        return JsonResponse({"status": "fail", "message": "No team allocated"})

    team_name = allocation.team_name
    print("Team:", team_name)

    try:
        data = json.loads(request.body)
        remarks = data.get("remarks", [])
        deleted = data.get("deleted", [])
        
        # FIXED: Only PPT for second review
        file_type = "ppt"
            
        print("File type:", file_type)
        print("Remarks count:", len(remarks))
        print("Deleted count:", len(deleted))
        
    except Exception as e:
        print("❌ JSON error:", e)
        return JsonResponse({"status": "fail", "message": "Invalid JSON"})

    inserted = 0
    updated = 0
    deleted_count = 0

    # Handle deletions
    if deleted:
        for heading in deleted:
            heading = heading.strip()
            if not heading:
                continue
                
            print(f"🗑️ Deleting: '{heading}' for {file_type}")
            
            deleted_count += SecondReviewRemark.objects.filter(
                team_name=team_name,
                mentor_name=mentor_name,
                heading=heading,
                file_type=file_type
            ).delete()[0]

    # Handle upserts
    for r in remarks:
        heading = (r.get("heading") or "").strip()
        remark = (r.get("remark") or "").strip()
        color = r.get("color") or "#ffe066"
        slide_number = r.get("slideNumber") or None

        if not heading or not remark:
            continue

        print(f"💾 Saving: '{heading}' for {file_type}")

        obj, created = SecondReviewRemark.objects.update_or_create(
            team_name=team_name,
            mentor_name=mentor_name,
            heading=heading,
            file_type=file_type,
            defaults={
                "remark": remark,
                "color": color,
            }
        )

        if created:
            inserted += 1
        else:
            updated += 1

    print(f"✅ Done for Second Review {file_type}: {inserted} new, {updated} updated, {deleted_count} deleted")
    
    return JsonResponse({
        "status": "success",
        "file_type": file_type,
        "inserted": inserted,
        "updated": updated,
        "deleted": deleted_count
    })


def save_third_remark(request):
    """
    Save remarks for PPT in Third Review.
    """
    print("🔥 save_third_remark CALLED")

    if request.method != "POST":
        return JsonResponse({"status": "fail", "message": "Invalid request"})

    mentor_name = request.session.get("mentor_name")
    print("Mentor:", mentor_name)

    allocation = AllocationResult.objects.filter(
        mentor_name=mentor_name
    ).first()

    if not allocation:
        print("❌ No allocation found")
        return JsonResponse({"status": "fail", "message": "No team allocated"})

    team_name = allocation.team_name
    print("Team:", team_name)

    try:
        data = json.loads(request.body)
        remarks = data.get("remarks", [])
        deleted = data.get("deleted", [])
        
        # FIXED: Only PPT for third review
        file_type = "ppt"
            
        print("File type:", file_type)
        print("Remarks count:", len(remarks))
        print("Deleted count:", len(deleted))
        
    except Exception as e:
        print("❌ JSON error:", e)
        return JsonResponse({"status": "fail", "message": "Invalid JSON"})

    inserted = 0
    updated = 0
    deleted_count = 0

    # Handle deletions
    if deleted:
        for heading in deleted:
            heading = heading.strip()
            if not heading:
                continue
                
            print(f"🗑️ Deleting: '{heading}' for {file_type}")
            
            deleted_count += ThirdReviewRemark.objects.filter(
                team_name=team_name,
                mentor_name=mentor_name,
                heading=heading,
                file_type=file_type
            ).delete()[0]

    # Handle upserts
    for r in remarks:
        heading = (r.get("heading") or "").strip()
        remark = (r.get("remark") or "").strip()
        color = r.get("color") or "#ffe066"
        slide_number = r.get("slideNumber") or None

        if not heading or not remark:
            continue

        print(f"💾 Saving: '{heading}' for {file_type}")

        obj, created = ThirdReviewRemark.objects.update_or_create(
            team_name=team_name,
            mentor_name=mentor_name,
            heading=heading,
            file_type=file_type,
            defaults={
                "remark": remark,
                "color": color,
            }
        )

        if created:
            inserted += 1
        else:
            updated += 1

    print(f"✅ Done for Third Review {file_type}: {inserted} new, {updated} updated, {deleted_count} deleted")
    
    return JsonResponse({
        "status": "success",
        "file_type": file_type,
        "inserted": inserted,
        "updated": updated,
        "deleted_count": deleted_count
    })

def clean_text(text):
    return re.sub(r'\(.*?\)', '', text).strip().lower()


@csrf_exempt
def save_evaluation(request):
    """
    📝 Save Zeroth Review Evaluation Marks into DOCX
    """

    if request.method != "POST":
        return JsonResponse(
            {"status": "fail", "message": "Invalid request method"},
            status=400
        )

    try:
        data = json.loads(request.body)
        team_name = data.get("team_name")
        evaluations = data.get("evaluations")  # dict

        if not team_name or not evaluations:
            return JsonResponse(
                {"status": "fail", "message": "Missing team name or evaluations"},
                status=400
            )

        # -------------------------------------------------
        # Safe team name (filesystem)
        # -------------------------------------------------
        team_name_fs = team_name.replace(" ", "_")

        # -------------------------------------------------
        # Paths
        # -------------------------------------------------
        template_path = os.path.join(
            settings.BASE_DIR,
            "allocation",
            "static",
            "zeroth_review_mark.docx"
        )

        output_dir = os.path.join(settings.BASE_DIR, "generated_docs")
        os.makedirs(output_dir, exist_ok=True)

        output_path = os.path.join(
            output_dir,
            f"{team_name_fs}_ZerothReview.docx"
        )

        print("[DEBUG] Output DOCX:", output_path)

        # -------------------------------------------------
        # Load existing doc OR template
        # -------------------------------------------------
        if os.path.exists(output_path):
            doc = Document(output_path)
        else:
            if not os.path.exists(template_path):
                return JsonResponse(
                    {
                        "status": "error",
                        "message": f"Template not found: {template_path}"
                    },
                    status=500
                )
            doc = Document(template_path)

        # -------------------------------------------------
        # Insert project title
        # -------------------------------------------------
        for para in doc.paragraphs:
            if "project title" in para.text.lower():
                para.text = f"Project Title: {team_name}"
                break

        # -------------------------------------------------
        # Locate Team Members table
        # -------------------------------------------------
        members_table = None
        for t in doc.tables:
            if "team members" in clean_text(t.cell(0, 0).text):
                members_table = t
                break

        if not members_table:
            return JsonResponse(
                {"status": "error", "message": "Team Members table not found"},
                status=500
            )

        # -------------------------------------------------
        # Existing members
        # -------------------------------------------------
        existing_names = []
        for r in members_table.rows[1:]:
            if len(r.cells) > 3 and r.cells[3].text.strip():
                existing_names.append(r.cells[3].text.strip())

        current_index = len(existing_names) + 1  # ✅ start from next S.No

        for member_key in evaluations.keys():
            clean_name = member_key.replace("team_member-", "").strip()
            if clean_name in existing_names:
                continue

            empty_row = next(
                (r for r in members_table.rows[1:] if not r.cells[3].text.strip()),
                None
            )

            if not empty_row:
                empty_row = members_table.add_row()
                for c in empty_row.cells:
                    c.text = ""

            empty_row.cells[0].text = str(current_index)
            empty_row.cells[1].text = "-"
            empty_row.cells[2].text = "-"
            empty_row.cells[3].text = clean_name

            existing_names.append(clean_name)
            current_index += 1

        # -------------------------------------------------
        # Locate Marks table
        # -------------------------------------------------
        marks_table = None
        for t in doc.tables:
            for row in t.rows:
                if any(
                    k in clean_text(row.cells[0].text)
                    for k in [
                        "project concept",
                        "literature review",
                        "relevance",
                        "project planning",
                        "methodology",
                        "presentation"
                    ]
                ):
                    marks_table = t
                    break
            if marks_table:
                break

        if not marks_table:
            return JsonResponse(
                {"status": "error", "message": "Marks table not found"},
                status=500
            )

        # -------------------------------------------------
        # Criteria map + total row
        # -------------------------------------------------
        criteria_map = {}
        total_row = None

        for i, row in enumerate(marks_table.rows):
            t0 = clean_text(row.cells[0].text)

            if "total" in t0:
                total_row = i

            for key in [
                "project concept",
                "literature review",
                "relevance",
                "project planning",
                "methodology",
                "presentation"
            ]:
                if key in t0:
                    criteria_map[key] = i

        if total_row is None:
            return JsonResponse(
                {"status": "error", "message": "Total row not found"},
                status=500
            )

        # -------------------------------------------------
        # Member → S.No map
        # -------------------------------------------------
        member_to_sno = {}
        for r in members_table.rows[1:]:
            if len(r.cells) > 3 and r.cells[3].text.strip():
                name = r.cells[3].text.strip().lower()
                sno = r.cells[0].text.strip()
                member_to_sno[name] = sno

        print("[DEBUG] Member → S.No:", member_to_sno)

        # -------------------------------------------------
        # Insert marks
        # -------------------------------------------------
        for member_key, marks_list in evaluations.items():
            name = member_key.replace("team_member-", "").strip().lower()
            sno = member_to_sno.get(name)

            if not sno:
                continue

            col = 3 + int(sno)  # ✅ correct column mapping

            if col >= len(marks_table.rows[0].cells):
                continue

            marks_dict = {}
            for item in marks_list:
                if "-" in item:
                    crit, val = item.rsplit("-", 1)
                    try:
                        marks_dict[crit.strip()] = int(val.lstrip("0") or "0")
                    except:
                        pass

            total = 0

            for crit, mark in marks_dict.items():
                ckey = clean_text(crit)
                row_index = next(
                    (
                        criteria_map[k]
                        for k in criteria_map
                        if k in ckey or ckey in k
                    ),
                    None
                )

                if row_index is not None:
                    marks_table.rows[row_index].cells[col].text = str(mark)
                    total += mark

            marks_table.rows[total_row].cells[col].text = str(total)

        # -------------------------------------------------
        # Safe save
        # -------------------------------------------------
        try:
            doc.save(output_path)
        except PermissionError:
            ts = time.strftime("%Y%m%d_%H%M%S")
            alt_path = os.path.join(
                output_dir,
                f"{team_name_fs}_ZerothReview_{ts}.docx"
            )
            doc.save(alt_path)
            output_path = alt_path

        return JsonResponse(
            {
                "status": "success",
                "message": "Marks inserted successfully",
                "file_path": output_path
            }
        )

    except Exception as e:
        import traceback
        traceback.print_exc()
        return JsonResponse(
            {"status": "error", "message": str(e)},
            status=500
        )


from django.http import FileResponse, JsonResponse # type: ignore


try:
    import pdfkit
    from docx2pdf import convert
except ImportError:
    pdfkit = None
    convert = None

from django.shortcuts import redirect

def download_docx(request, team_name):
    """
    📥 Download Zeroth Review DOCX (CLOUDINARY ONLY)
    """

    if not team_name:
        return JsonResponse(
            {"status": "fail", "message": "Invalid team name"},
            status=400
        )

    # -------------------------------------------------
    # Get allocation by team name
    # -------------------------------------------------
    allocation = AllocationResult.objects.filter(
        team_name=team_name
    ).first()

    if not allocation:
        return JsonResponse(
            {"status": "fail", "message": "Team not found"},
            status=404
        )

    # -------------------------------------------------
    # Cloudinary DOCX URL
    # -------------------------------------------------
    docx_url = allocation.zeroth_review_docx_url

    if not docx_url:
        return JsonResponse(
            {
                "status": "fail",
                "message": "DOCX not uploaded to Cloudinary"
            },
            status=404
        )

    print(f"[DEBUG] Redirecting to Cloudinary DOCX: {docx_url}")

    # -------------------------------------------------
    # Redirect to Cloudinary (download handled by Cloudinary)
    # -------------------------------------------------
    return redirect(docx_url)


import pdfkit
try:
    import pdfkit
    from docx2pdf import convert
except ImportError:
    pdfkit = None
    convert = None
from django.http import FileResponse, JsonResponse
from tempfile import NamedTemporaryFile

def download_pdf(request, team_name):
    """
    📥 Download Zeroth Review PDF (CLOUDINARY ONLY)
    """

    if not team_name:
        return JsonResponse(
            {"status": "fail", "message": "Invalid team name"},
            status=400
        )

    # -------------------------------------------------
    # Fetch allocation
    # -------------------------------------------------
    allocation = AllocationResult.objects.filter(
        team_name=team_name
    ).first()

    if not allocation:
        return JsonResponse(
            {"status": "fail", "message": "Team not found"},
            status=404
        )

    # -------------------------------------------------
    # Cloudinary PDF URL
    # -------------------------------------------------
    pdf_url = allocation.zeroth_review_pdf_url

    if not pdf_url:
        return JsonResponse(
            {
                "status": "fail",
                "message": "PDF not uploaded to Cloudinary"
            },
            status=404
        )

    print(f"[DEBUG] Redirecting to Cloudinary PDF: {pdf_url}")

    # -------------------------------------------------
    # Redirect (Cloudinary handles download)
    # -------------------------------------------------
    return redirect(pdf_url)

import os, json, time

def clean_text(text):
    return text.strip().lower()


import time


import json, os, io, time, traceback

@csrf_exempt
def save_evaluation_review1(request):
    """
    📝 Save FIRST REVIEW Evaluation Marks
    📥 DIRECT DOCX DOWNLOAD (NO LOCAL SAVE)
    """

    if request.method != "POST":
        return JsonResponse(
            {"status": "fail", "message": "Invalid request method"},
            status=400
        )

    try:
        data = json.loads(request.body)
        team_name = data.get("team_name")
        evaluations = data.get("evaluations")  # {"team_member-X": [marks]}

        if not team_name or not evaluations:
            return JsonResponse(
                {"status": "fail", "message": "Missing team name or evaluations"},
                status=400
            )

        team_name_fs = team_name.replace(" ", "_")

        # -------------------------------------------------
        # Load DOCX template
        # -------------------------------------------------
        template_path = os.path.join(
            settings.BASE_DIR,
            "allocation",
            "static",
            "first_review_mark.docx"
        )

        if not os.path.exists(template_path):
            return JsonResponse(
                {"status": "error", "message": "DOCX template not found"},
                status=500
            )

        doc = Document(template_path)

        # -------------------------------------------------
        # Update title
        # -------------------------------------------------
        for para in doc.paragraphs:
            if "review 1" in para.text.lower():
                para.text = f"Review 1 Evaluation - {team_name}"
                break

        # -------------------------------------------------
        # TEAM MEMBERS TABLE (Table 0)
        # -------------------------------------------------
        members_table = doc.tables[0]
        start_row = 2
        existing_names = []

        for r in members_table.rows[start_row:]:
            if len(r.cells) >= 4 and r.cells[3].text.strip():
                existing_names.append(r.cells[3].text.strip())

        current_index = len(existing_names) + 1

        for member_key in evaluations.keys():
            name = member_key.replace("team_member-", "").strip()

            if name in existing_names:
                continue

            if start_row + current_index - 1 >= len(members_table.rows):
                members_table.add_row()

            row = members_table.rows[start_row + current_index - 1]
            row.cells[0].text = str(current_index)
            row.cells[3].text = name

            existing_names.append(name)
            current_index += 1

        # -------------------------------------------------
        # Map MEMBER → S.NO
        # -------------------------------------------------
        member_to_sno = {}
        for r in members_table.rows[start_row:]:
            if len(r.cells) >= 4 and r.cells[3].text.strip():
                member_to_sno[
                    r.cells[3].text.strip().lower()
                ] = r.cells[0].text.strip()

        # -------------------------------------------------
        # MARKS TABLE (Table 1)
        # -------------------------------------------------
        marks_table = doc.tables[1]

        # Detect TOTAL row
        total_row = None
        for i, row in enumerate(marks_table.rows):
            if "total" in row.cells[0].text.lower():
                total_row = i
                break

        if total_row is None:
            total_row = len(marks_table.rows) - 1

        # Detect S.NO → column mapping
        sno_col_map = {}
        sno_row_idx = None

        for i, row in enumerate(marks_table.rows):
            for idx, cell in enumerate(row.cells):
                if cell.text.strip().isdigit():
                    sno_col_map[cell.text.strip()] = idx
                    sno_row_idx = i
            if sno_col_map:
                break

        print("[DEBUG] S.NO → Column:", sno_col_map)

        # -------------------------------------------------
        # Insert marks
        # -------------------------------------------------
        for member_key, marks_list in evaluations.items():
            name = member_key.replace("team_member-", "").strip().lower()
            sno = member_to_sno.get(name)

            if not sno:
                continue

            col_idx = sno_col_map.get(sno)
            if col_idx is None:
                continue

            total = 0
            row_idx = sno_row_idx + 1

            for mark in marks_list:
                if row_idx >= total_row:
                    break
                try:
                    marks_table.rows[row_idx].cells[col_idx].text = str(mark)
                    total += int(mark)
                except Exception:
                    pass
                row_idx += 1

            marks_table.rows[total_row].cells[col_idx].text = str(total)

        # -------------------------------------------------
        # STREAM DOCX (NO LOCAL SAVE)
        # -------------------------------------------------
        buffer = io.BytesIO()
        doc.save(buffer)
        buffer.seek(0)

        response = HttpResponse(
            buffer.getvalue(),
            content_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        )
        response["Content-Disposition"] = (
            f'attachment; filename="{team_name_fs}_Review1.docx"'
        )

        return response

    except Exception as e:
        import traceback
        traceback.print_exc()
        return JsonResponse(
            {"status": "error", "message": str(e)},
            status=500
        )

def save_evaluation_review2(request):
    """
    📝 Save Second REVIEW Evaluation Marks into DOCX
    """

    if request.method != "POST":
        return JsonResponse(
            {"status": "fail", "message": "Invalid request method"},
            status=400
        )

    try:
        data = json.loads(request.body)
        team_name = data.get("team_name")
        evaluations = data.get("evaluations")  # {"member_name": [marks list]}

        if not team_name or not evaluations:
            return JsonResponse(
                {"status": "fail", "message": "Missing team name or evaluations"},
                status=400
            )

        # -------------------------------------------------
        # Safe team name (filesystem)
        # -------------------------------------------------
        team_name_fs = team_name.replace(" ", "_")

        # -------------------------------------------------
        # Paths
        # -------------------------------------------------
        template_path = os.path.join(
            settings.BASE_DIR,
            "allocation",
            "static",
            "second_review_mark.docx"
        )

        output_dir = os.path.join(settings.BASE_DIR, "generated_docs")
        os.makedirs(output_dir, exist_ok=True)

        output_path = os.path.join(
            output_dir,
            f"{team_name_fs}_Review2.docx"
        )

        print("[DEBUG] Review2 output:", output_path)

        # -------------------------------------------------
        # Load existing doc OR template
        # -------------------------------------------------
        if os.path.exists(output_path):
            doc = Document(output_path)
        else:
            if not os.path.exists(template_path):
                return JsonResponse(
                    {
                        "status": "error",
                        "message": f"Template not found: {template_path}"
                    },
                    status=500
                )
            doc = Document(template_path)

        # -------------------------------------------------
        # Update title
        # -------------------------------------------------
        for para in doc.paragraphs:
            if "review 2" in para.text.lower():
                para.text = f"Review 2 Evaluation - {team_name}"
                break

        # -------------------------------------------------
        # TEAM MEMBERS table (assumed first table)
        # -------------------------------------------------
        members_table = doc.tables[0]

        start_row = 2  # after headers
        existing_names = []

        for r in members_table.rows[start_row:]:
            if len(r.cells) >= 4 and r.cells[3].text.strip():
                existing_names.append(r.cells[3].text.strip())

        current_index = len(existing_names) + 1

        for member_key in evaluations.keys():
            clean_name = member_key.replace("team_member-", "").strip()

            if clean_name in existing_names:
                continue

            row_index = start_row + (current_index - 1)
            if row_index >= len(members_table.rows):
                members_table.add_row()

            members_table.rows[row_index].cells[0].text = str(current_index)
            members_table.rows[row_index].cells[3].text = clean_name

            existing_names.append(clean_name)
            current_index += 1

        # -------------------------------------------------
        # Map member → S.NO
        # -------------------------------------------------
        member_to_sno = {}
        for r in members_table.rows[start_row:]:
            if len(r.cells) >= 4 and r.cells[3].text.strip():
                name = r.cells[3].text.strip().lower()
                sno = r.cells[0].text.strip()
                member_to_sno[name] = sno

        print("[DEBUG] Member → S.NO:", member_to_sno)

        # -------------------------------------------------
        # MARKS table (assumed second table)
        # -------------------------------------------------
        marks_table = doc.tables[1]

        # -------------------------------------------------
        # Detect TOTAL row
        # -------------------------------------------------
        total_row = None
        for i, row in enumerate(marks_table.rows):
            if "total" in row.cells[0].text.lower():
                total_row = i
                break

        if total_row is None:
            total_row = len(marks_table.rows) - 1

        # -------------------------------------------------
        # Detect S.NO → column mapping
        # -------------------------------------------------
        sno_col_map = {}
        sno_row_idx = None

        for i, row in enumerate(marks_table.rows):
            for idx, cell in enumerate(row.cells):
                if cell.text.strip().isdigit():
                    sno_col_map[cell.text.strip()] = idx
                    sno_row_idx = i
            if sno_col_map:
                break

        print("[DEBUG] S.NO → Column:", sno_col_map)

        # -------------------------------------------------
        # Insert marks
        # -------------------------------------------------
        for member_key, marks_list in evaluations.items():
            clean_name = member_key.replace("team_member-", "").strip().lower()
            sno = member_to_sno.get(clean_name)

            if not sno:
                continue

            col_idx = sno_col_map.get(sno)
            if col_idx is None:
                continue

            total = 0
            row_idx = sno_row_idx + 1

            for mark in marks_list:
                if row_idx >= total_row:
                    break
                try:
                    marks_table.rows[row_idx].cells[col_idx].text = str(mark)
                    total += int(mark)
                except:
                    pass
                row_idx += 1

            marks_table.rows[total_row].cells[col_idx].text = str(total)

        # -------------------------------------------------
        # Safe save
        # -------------------------------------------------
        try:
            doc.save(output_path)
        except PermissionError:
            ts = time.strftime("%Y%m%d_%H%M%S")
            alt = os.path.join(
                output_dir,
                f"{team_name_fs}_Review2_{ts}.docx"
            )
            doc.save(alt)
            output_path = alt

        return JsonResponse(
            {
                "status": "success",
                "message": "Review 2 marks saved successfully",
                "file_path": output_path
            }
        )

    except Exception as e:
        import traceback
        traceback.print_exc()
        return JsonResponse(
            {"status": "error", "message": str(e)},
            status=500
        )

def save_evaluation_review3(request):
    """
    📝 Save THIRD REVIEW Evaluation Marks into DOCX
    """
    print("hello")
    if request.method != "POST":
        return JsonResponse(
            {"status": "fail", "message": "Invalid request method"},
            status=400
        )

    try:
        data = json.loads(request.body)
        team_name = data.get("team_name")
        evaluations = data.get("evaluations")  # {"member_name": [marks list]}

        if not team_name or not evaluations:
            return JsonResponse(
                {"status": "fail", "message": "Missing team name or evaluations"},
                status=400
            )

        # -------------------------------------------------
        # Safe team name (filesystem)
        # -------------------------------------------------
        team_name_fs = team_name.replace(" ", "_")

        # -------------------------------------------------
        # Paths
        # -------------------------------------------------
        template_path = os.path.join(
            settings.BASE_DIR,
            "allocation",
            "static",
            "third_review_mark.docx"
        )

        output_dir = os.path.join(settings.BASE_DIR, "generated_docs")
        os.makedirs(output_dir, exist_ok=True)

        output_path = os.path.join(
            output_dir,
            f"{team_name_fs}_Review3.docx"
        )

        print("[DEBUG] Review3 output:", output_path)

        # -------------------------------------------------
        # Load existing doc OR template
        # -------------------------------------------------
        if os.path.exists(output_path):
            doc = Document(output_path)
        else:
            if not os.path.exists(template_path):
                return JsonResponse(
                    {
                        "status": "error",
                        "message": f"Template not found: {template_path}"
                    },
                    status=500
                )
            doc = Document(template_path)

        # -------------------------------------------------
        # Update title
        # -------------------------------------------------
        for para in doc.paragraphs:
            if "review 3" in para.text.lower():
                para.text = f"Review 3 Evaluation - {team_name}"
                break

        # -------------------------------------------------
        # TEAM MEMBERS table (assumed first table)
        # -------------------------------------------------
        members_table = doc.tables[0]

        start_row = 2  # after headers
        existing_names = []

        for r in members_table.rows[start_row:]:
            if len(r.cells) >= 4 and r.cells[3].text.strip():
                existing_names.append(r.cells[3].text.strip())

        current_index = len(existing_names) + 1

        for member_key in evaluations.keys():
            clean_name = member_key.replace("team_member-", "").strip()

            if clean_name in existing_names:
                continue

            row_index = start_row + (current_index - 1)
            if row_index >= len(members_table.rows):
                members_table.add_row()

            members_table.rows[row_index].cells[0].text = str(current_index)
            members_table.rows[row_index].cells[3].text = clean_name

            existing_names.append(clean_name)
            current_index += 1

        # -------------------------------------------------
        # Map member → S.NO
        # -------------------------------------------------
        member_to_sno = {}
        for r in members_table.rows[start_row:]:
            if len(r.cells) >= 4 and r.cells[3].text.strip():
                name = r.cells[3].text.strip().lower()
                sno = r.cells[0].text.strip()
                member_to_sno[name] = sno

        print("[DEBUG] Member → S.NO:", member_to_sno)

        # -------------------------------------------------
        # MARKS table (assumed second table)
        # -------------------------------------------------
        marks_table = doc.tables[1]

        # -------------------------------------------------
        # Detect TOTAL row
        # -------------------------------------------------
        total_row = None
        for i, row in enumerate(marks_table.rows):
            if "total" in row.cells[0].text.lower():
                total_row = i
                break

        if total_row is None:
            total_row = len(marks_table.rows) - 1

        # -------------------------------------------------
        # Detect S.NO → column mapping
        # -------------------------------------------------
        sno_col_map = {}
        sno_row_idx = None

        for i, row in enumerate(marks_table.rows):
            for idx, cell in enumerate(row.cells):
                if cell.text.strip().isdigit():
                    sno_col_map[cell.text.strip()] = idx
                    sno_row_idx = i
            if sno_col_map:
                break

        print("[DEBUG] S.NO → Column:", sno_col_map)

        # -------------------------------------------------
        # Insert marks
        # -------------------------------------------------
        for member_key, marks_list in evaluations.items():
            clean_name = member_key.replace("team_member-", "").strip().lower()
            sno = member_to_sno.get(clean_name)

            if not sno:
                continue

            col_idx = sno_col_map.get(sno)
            if col_idx is None:
                continue

            total = 0
            row_idx = sno_row_idx + 1

            for mark in marks_list:
                if row_idx >= total_row:
                    break
                try:
                    marks_table.rows[row_idx].cells[col_idx].text = str(mark)
                    total += int(mark)
                except:
                    pass
                row_idx += 1

            marks_table.rows[total_row].cells[col_idx].text = str(total)

        # -------------------------------------------------
        # Safe save
        # -------------------------------------------------
        try:
            doc.save(output_path)
        except PermissionError:
            ts = time.strftime("%Y%m%d_%H%M%S")
            alt = os.path.join(
                output_dir,
                f"{team_name_fs}_Review3_{ts}.docx"
            )
            doc.save(alt)
            output_path = alt

        return JsonResponse(
            {
                "status": "success",
                "message": "Review 2 marks saved successfully",
                "file_path": output_path
            }
        )

    except Exception as e:
        import traceback
        traceback.print_exc()
        return JsonResponse(
            {"status": "error", "message": str(e)},
            status=500
        )


@csrf_exempt
def request_reupload(request):
    """Mentor requests student to re-upload files - clears ALL zeroth review data"""
    mentor_name = request.session.get("mentor_name")
    username = request.session.get("username")
    
    if not mentor_name:
        return JsonResponse({"status": "fail", "message": "Not logged in"}, status=401)
    
    if request.method != "POST":
        return JsonResponse({"status": "fail", "message": "POST only"}, status=405)
    
    try:
        data = json.loads(request.body.decode('utf-8'))
        team_name = data.get("team_name")
        reason = data.get("reason", "Please re-upload your files.")
        
        allocation = AllocationResult.objects.filter(
            mentor_name=mentor_name, 
            team_name=team_name
        ).first()
        
        if not allocation:
            return JsonResponse({"status": "fail", "message": "Team not found"}, status=404)
        
        # Get team and set reupload flag using EXISTING fields only
        team = Team.objects.filter(project_title=team_name).first()
        if team:
            # Use existing modification fields to track reupload request
            team.status = 'pending_update'
            team.modification_reason = f"[REUPLOAD REQUESTED by {mentor_name}]: {reason}"
            # Clear annotations belonging to the previous version of this stage.
            ReviewDocumentRemark.objects.filter(
                team_name=team_name, review_stage="zero"
            ).delete()
            team.needs_update_problem = True  # Flag that something needs update
            team.save()
            
            # 🔥 DELETE ALL zeroth review related data for this team (no schema changes)
            
            # Preserve the submitted document so the student can still view it.
            # The stage-specific upload gate below permits replacement only now.
            files_deleted = 0
            
            # 2. Delete all zeroth review remarks/highlights
            remarks_deleted, _ = ZerothReviewRemark.objects.filter(
                team_name=team_name,
                mentor_name=mentor_name
            ).delete()
            print(f"🔥 Deleted {remarks_deleted} ZerothReviewRemark records")
            
            # 3. Delete all annotations (PDF.js highlights)
            annotations_deleted, _ = Annotation.objects.filter(
                team__team_name=team_name,
                mentor=mentor_name
            ).delete()
            print(f"🔥 Deleted {annotations_deleted} Annotation records")
            
            # 4. Delete ProjectRemarks (annotated PDFs)
            project_remarks_deleted, _ = ProjectRemarks.objects.filter(
                team_name=team_name,
                review_type="zero"
            ).delete()
            print(f"🔥 Deleted {project_remarks_deleted} ProjectRemarks records")
            
            return JsonResponse({
                "status": "success", 
                "message": "Re-upload requested. Previous annotations were cleared; your current files remain available until you replace them.",
                "cleared": {
                    "files": files_deleted,
                    "remarks": remarks_deleted,
                    "annotations": annotations_deleted,
                    "project_remarks": project_remarks_deleted
                }
            })
        else:
            return JsonResponse({"status": "fail", "message": "Team not found"}, status=404)
            
    except Exception as e:
        import traceback
        traceback.print_exc()
        return JsonResponse({"status": "fail", "message": str(e)}, status=500)


import traceback


@csrf_exempt
def request_reupload_first(request):
    """Mentor requests student to re-upload files - clears ALL first review data"""
    mentor_name = request.session.get("mentor_name")
    
    if not mentor_name:
        return JsonResponse({"status": "fail", "message": "Not logged in"}, status=401)
    
    if request.method != "POST":
        return JsonResponse({"status": "fail", "message": "POST only"}, status=405)
    
    try:
        data = json.loads(request.body.decode('utf-8'))
        team_name = data.get("team_name")
        reason = data.get("reason", "Please re-upload your files.")
        
        allocation = AllocationResult.objects.filter(
            mentor_name=mentor_name, 
            team_name=team_name
        ).first()
        
        if not allocation:
            return JsonResponse({"status": "fail", "message": "Team not found"}, status=404)
        
        # Get team and set reupload flag using EXISTING fields only
        team = Team.objects.filter(project_title=team_name).first()
        if team:
            # Use existing modification fields to track reupload request
            team.status = 'pending_update'
            team.modification_reason = f"[FIRST REVIEW REUPLOAD REQUESTED by {mentor_name}]: {reason}"
            # Clear annotations belonging to the previous version of this stage.
            ReviewDocumentRemark.objects.filter(
                team_name=team_name, review_stage="one"
            ).delete()
            team.needs_update_problem = True
            team.save()
            
            # 🔥 DELETE ALL first review related data for this team
            
            # 1. Delete ProjectFile records (uploaded files for first review)
            # First Review uploads are stored by the dynamic workflow
            # with review_type="one"; older records may use "first".
            files_deleted, _ = ProjectFile.objects.filter(
                team_name=team_name,
                review_type__in=("first", "one")
            ).delete()
            print(f"🔥 Deleted {files_deleted} ProjectFile records for first review {team_name}")
            
            # 2. Delete all first review remarks/highlights
            remarks_deleted, _ = FirstReviewRemark.objects.filter(
                team_name=team_name,
                mentor_name=mentor_name
            ).delete()
            print(f"🔥 Deleted {remarks_deleted} FirstReviewRemark records")
            
            # 3. Delete all annotations (PDF.js highlights)
            annotations_deleted, _ = Annotation.objects.filter(
                team__team_name=team_name,
                mentor=mentor_name
            ).delete()
            print(f"🔥 Deleted {annotations_deleted} Annotation records")
            
            # 4. Delete ProjectRemarks (annotated PDFs)
            project_remarks_deleted, _ = ProjectRemarks.objects.filter(
                team_name=team_name,
                review_type__in=("first", "one")
            ).delete()
            print(f"🔥 Deleted {project_remarks_deleted} ProjectRemarks records")
            
            return JsonResponse({
                "status": "success", 
                "message": "Re-upload requested. All previous first review data cleared.",
                "cleared": {
                    "files": files_deleted,
                    "remarks": remarks_deleted,
                    "annotations": annotations_deleted,
                    "project_remarks": project_remarks_deleted
                }
            })
        else:
            return JsonResponse({"status": "fail", "message": "Team not found"}, status=404)
            
    except Exception as e:
        traceback.print_exc()
        return JsonResponse({"status": "fail", "message": str(e)}, status=500)


@csrf_exempt
def request_reupload_second(request):
    """Mentor requests student to re-upload files - clears ALL second review data"""
    mentor_name = request.session.get("mentor_name")
    
    if not mentor_name:
        return JsonResponse({"status": "fail", "message": "Not logged in"}, status=401)
    
    if request.method != "POST":
        return JsonResponse({"status": "fail", "message": "POST only"}, status=405)
    
    try:
        data = json.loads(request.body.decode('utf-8'))
        team_name = data.get("team_name")
        reason = data.get("reason", "Please re-upload your files.")
        
        allocation = AllocationResult.objects.filter(
            mentor_name=mentor_name, 
            team_name=team_name
        ).first()
        
        if not allocation:
            return JsonResponse({"status": "fail", "message": "Team not found"}, status=404)
        
        team = Team.objects.filter(project_title=team_name).first()
        if team:
            team.status = 'pending_update'
            team.modification_reason = f"[SECOND REVIEW REUPLOAD REQUESTED by {mentor_name}]: {reason}"
            # Clear annotations belonging to the previous version of this stage.
            ReviewDocumentRemark.objects.filter(
                team_name=team_name, review_stage="two"
            ).delete()
            team.needs_update_problem = True
            team.save()
            
            # Delete all second review data
            files_deleted, _ = ProjectFile.objects.filter(
                team_name=team_name, 
                review_type="second"
            ).delete()
            
            remarks_deleted, _ = SecondReviewRemark.objects.filter(
                team_name=team_name,
                mentor_name=mentor_name
            ).delete()
            
            annotations_deleted, _ = Annotation.objects.filter(
                team__team_name=team_name,
                mentor=mentor_name
            ).delete()
            
            project_remarks_deleted, _ = ProjectRemarks.objects.filter(
                team_name=team_name,
                review_type="second"
            ).delete()
            
            return JsonResponse({
                "status": "success", 
                "message": "Re-upload requested. All previous second review data cleared.",
                "cleared": {
                    "files": files_deleted,
                    "remarks": remarks_deleted,
                    "annotations": annotations_deleted,
                    "project_remarks": project_remarks_deleted
                }
            })
        else:
            return JsonResponse({"status": "fail", "message": "Team not found"}, status=404)
            
    except Exception as e:
        traceback.print_exc()
        return JsonResponse({"status": "fail", "message": str(e)}, status=500)


@csrf_exempt
def request_reupload_third(request):
    """Mentor requests student to re-upload files - clears ALL third review data"""
    mentor_name = request.session.get("mentor_name")
    
    if not mentor_name:
        return JsonResponse({"status": "fail", "message": "Not logged in"}, status=401)
    
    if request.method != "POST":
        return JsonResponse({"status": "fail", "message": "POST only"}, status=405)
    
    try:
        data = json.loads(request.body.decode('utf-8'))
        team_name = data.get("team_name")
        reason = data.get("reason", "Please re-upload your files.")
        
        allocation = AllocationResult.objects.filter(
            mentor_name=mentor_name, 
            team_name=team_name
        ).first()
        
        if not allocation:
            return JsonResponse({"status": "fail", "message": "Team not found"}, status=404)
        
        team = Team.objects.filter(project_title=team_name).first()
        if team:
            team.status = 'pending_update'
            team.modification_reason = f"[THIRD REVIEW REUPLOAD REQUESTED by {mentor_name}]: {reason}"
            # Clear annotations belonging to the previous version of this stage.
            ReviewDocumentRemark.objects.filter(
                team_name=team_name, review_stage="three"
            ).delete()
            team.needs_update_problem = True
            team.save()
            
            # Delete all third review data
            files_deleted, _ = ProjectFile.objects.filter(
                team_name=team_name, 
                review_type="third"
            ).delete()
            
            remarks_deleted, _ = ThirdReviewRemark.objects.filter(
                team_name=team_name,
                mentor_name=mentor_name
            ).delete()
            
            annotations_deleted, _ = Annotation.objects.filter(
                team__team_name=team_name,
                mentor=mentor_name
            ).delete()
            
            project_remarks_deleted, _ = ProjectRemarks.objects.filter(
                team_name=team_name,
                review_type="third"
            ).delete()
            
            return JsonResponse({
                "status": "success", 
                "message": "Re-upload requested. All previous third review data cleared.",
                "cleared": {
                    "files": files_deleted,
                    "remarks": remarks_deleted,
                    "annotations": annotations_deleted,
                    "project_remarks": project_remarks_deleted
                }
            })
        else:
            return JsonResponse({"status": "fail", "message": "Team not found"}, status=404)
            
    except Exception as e:
        traceback.print_exc()
        return JsonResponse({"status": "fail", "message": str(e)}, status=500)
    
# =========================
# HOD API ENDPOINTS (for AJAX)
# =========================

def hod_required(view_func):
    """Decorator to check if HOD is logged in"""
    def wrapper(request, *args, **kwargs):
        hod_info = get_hod_session(request)
        if not hod_info['id']:
            return redirect("login")
        return view_func(request, *args, **kwargs)
    return wrapper


@hod_required
def api_students(request):
    students = Student.objects.all().order_by('student_id')
    data = []
    for s in students:
        team = Team.objects.filter(members__contains=s.student_id).first()
        data.append({
            'student_id': s.student_id,
            'name': s.name,
            'cgpa': str(s.cgpa),
            'class': s.clas or get_class_from_roll(s.student_id),
            'team_name': team.project_title if team else 'Not Assigned'
        })
    return JsonResponse({'students': data})


@hod_required
def api_mentors(request):
    mentors = Mentor.objects.all().order_by('name')
    data = []
    for m in mentors:
        alloc_count = AllocationResult.objects.filter(mentor_name=m.name).count()
        data.append({
            'username': m.username,
            'name': m.name,
            'primary_domain': m.primary_domain,
            'experience': m.experience,
            'teams_count': alloc_count
        })
    return JsonResponse({'mentors': data})


@hod_required
def api_teams(request):
    teams = Team.objects.all().order_by('-created_at')
    data = []
    for t in teams:
        members = t.members.split(',') if t.members else []
        allocation = AllocationResult.objects.filter(team_name=t.project_title).first()
        data.append({
            'id': t.id,
            'project_title': t.project_title,
            'domain': t.domain,
            'student_class': t.student_class,
            'member_count': len(members),
            'status': t.status,
            'mentor_name': allocation.mentor_name if allocation else 'Not Assigned'
        })
    return JsonResponse({'teams': data})


@hod_required
def api_allocations(request):
    allocations = AllocationResult.objects.all().order_by('-allocated_at')
    data = []
    for a in allocations:
        data.append({
            'id': a.id,
            'team_name': a.team_name,
            'team_domain': a.team_domain,
            'mentor_name': a.mentor_name,
            'mentor_domain': a.mentor_domain,
            'similarity_score': a.similarity_score
        })
    return JsonResponse({'allocations': data})


@hod_required
def api_unallocated_teams(request):
    allocated = AllocationResult.objects.values_list('team_name', flat=True)
    teams = Team.objects.exclude(project_title__in=allocated)
    data = [{'project_title': t.project_title, 'domain': t.domain} for t in teams]
    return JsonResponse({'teams': data})


@hod_required
def api_available_students(request):
    used_ids = set()
    for t in Team.objects.all():
        if t.members:
            used_ids.update(t.members.split(','))
    students = Student.objects.exclude(student_id__in=used_ids).order_by('name')
    data = [{'student_id': s.student_id, 'name': s.name, 'class': s.clas or get_class_from_roll(s.student_id)} for s in students]
    return JsonResponse({'students': data})


@hod_required
def api_reviews(request):
    teams = Team.objects.all().order_by('project_title')
    data = []
    for team in teams:
        allocation = AllocationResult.objects.filter(team_name=team.project_title).first()
        files = {
            'zeroth': {
                'abstract': ProjectFile.objects.filter(team_name=team.project_title, review_type='zero', file_type='abstract').exists(),
                'pdf': ProjectFile.objects.filter(team_name=team.project_title, review_type='zero', file_type='pdf').exists(),
                'ppt': ProjectFile.objects.filter(team_name=team.project_title, review_type='zero', file_type='ppt').exists(),
            },
            'first': {'ppt': ProjectFile.objects.filter(team_name=team.project_title, review_type='one', file_type='ppt').exists()},
            'second': {'ppt': ProjectFile.objects.filter(team_name=team.project_title, review_type='two', file_type='ppt').exists()},
            'third': {'ppt': ProjectFile.objects.filter(team_name=team.project_title, review_type='three', file_type='ppt').exists()},
        }
        remarks_count = {
            'zeroth': ZerothReviewRemark.objects.filter(team_name=team.project_title).count(),
            'first': FirstReviewRemark.objects.filter(team_name=team.project_title).count(),
            'second': SecondReviewRemark.objects.filter(team_name=team.project_title).count(),
            'third': ThirdReviewRemark.objects.filter(team_name=team.project_title).count(),
        }
        data.append({
            'team_name': team.project_title,
            'mentor_name': allocation.mentor_name if allocation else None,
            'files': files,
            'remarks_count': remarks_count
        })
    return JsonResponse({'reviews': data})


@hod_required
def api_announcements(request):
    hod_info = get_hod_session(request)
    visible_statuses = AnnouncementStatus.objects.filter(
        receiver_role="hod",
        receiver_id=hod_info["username"],
    ).select_related("announcement").order_by("-announcement__created_at")
    visible_statuses.filter(seen_at__isnull=True).update(seen_at=timezone.now())
    data = [{
        'id': status.announcement_id,
        'title': status.announcement.title,
        'ann_type': status.announcement.ann_type,
        'target_role': status.announcement.target_role,
        'message': status.announcement.message,
        'created_by_name': status.announcement.created_by_name,
        'created_at': status.announcement.created_at.isoformat() if status.announcement.created_at else None,
        'circular_pdf_url': status.announcement.circular_pdf.url if status.announcement.circular_pdf else None,
    } for status in visible_statuses]
    return JsonResponse({'announcements': data})


# =========================
# HOD ACTION VIEWS
# =========================

@hod_required
@require_POST
def hod_add_student(request):
    try:
        student_id = request.POST.get('student_id', '').strip().upper()
        name = request.POST.get('name', '').strip()
        cgpa = request.POST.get('cgpa', '0')
        clas = request.POST.get('class', '').strip()
        password = request.POST.get('password', 'student123')
        if not student_id or not name:
            return JsonResponse({"status": "error", "message": "ID and Name required"})
        Student.objects.update_or_create(
            student_id=student_id,
            defaults={'name': name, 'cgpa': float(cgpa) if cgpa else 0.0, 'clas': clas or get_class_from_roll(student_id)}
        )
        Stu_Login.objects.update_or_create(username=student_id, defaults={'password': password})
        return JsonResponse({"status": "success", "message": "Student created successfully"})
    except Exception as e:
        return JsonResponse({"status": "error", "message": str(e)})


@hod_required
@require_POST
def hod_delete_student(request, student_id):
    try:
        with transaction.atomic():
            for team in Team.objects.all():
                if team.members and student_id in team.members.split(','):
                    members = team.members.split(',')
                    names = team.member_names.split(',') if team.member_names else []
                    try:
                        idx = members.index(student_id)
                        members.pop(idx)
                        if idx < len(names):
                            names.pop(idx)
                    except ValueError:
                        pass
                    if len(members) < 3:
                        team.delete()
                    else:
                        team.members = ','.join(members)
                        team.member_names = ','.join(names)
                        team.save()
            Stu_Login.objects.filter(username=student_id).delete()
            Student.objects.filter(student_id=student_id).delete()
            return JsonResponse({"status": "success", "message": "Student deleted"})
    except Exception as e:
        return JsonResponse({"status": "error", "message": str(e)})


@hod_required
@require_POST
def hod_add_mentor(request):
    try:
        username = request.POST.get('username', '').strip()
        name = request.POST.get('name', '').strip()
        primary_domain = request.POST.get('primary_domain', '').strip()
        experience = request.POST.get('experience', '0')
        alt_domains = request.POST.get('alternative_domains', '').strip()
        password = request.POST.get('password', 'mentor123')
        if not username or not name:
            return JsonResponse({"status": "error", "message": "Username and Name required"})
        Mentor.objects.update_or_create(
            username=username,
            defaults={'name': name, 'primary_domain': primary_domain, 'experience': int(experience) if experience else 0, 'alternative_domains': alt_domains if alt_domains else None}
        )
        Mentor_Login.objects.update_or_create(username=username, defaults={'name': name, 'password': password})
        return JsonResponse({"status": "success", "message": "Mentor created successfully"})
    except Exception as e:
        return JsonResponse({"status": "error", "message": str(e)})


@hod_required
@require_POST
def hod_delete_mentor(request, username):
    try:
        with transaction.atomic():
            mentor = Mentor.objects.filter(username=username).first()
            if mentor:
                AllocationResult.objects.filter(mentor_name=mentor.name).delete()
                Mentor_Login.objects.filter(username=username).delete()
                mentor.delete()
            return JsonResponse({"status": "success", "message": "Mentor deleted"})
    except Exception as e:
        return JsonResponse({"status": "error", "message": str(e)})


@hod_required
@require_POST
def hod_create_team(request):
    try:
        project_title = request.POST.get('project_title', '').strip()
        domain = request.POST.get('domain', '').strip().upper()
        student_class = request.POST.get('student_class', '').strip()
        members = request.POST.get('members', '').split(',')
        member_names = request.POST.get('member_names', '').split(',')
        if not project_title or len(members) < 3:
            return JsonResponse({"status": "error", "message": "Title and at least 3 members required"})
        Team.objects.create(
            project_title=project_title,
            student_class=student_class,
            domain=domain,
            members=','.join(members),
            member_names=','.join(member_names),
            status='approved',
            leader_id=members[0] if members else None
        )
        return JsonResponse({"status": "success", "message": "Team created successfully"})
    except Exception as e:
        return JsonResponse({"status": "error", "message": str(e)})


@hod_required
@require_POST
def hod_delete_team(request, team_id):
    try:
        with transaction.atomic():
            team = get_object_or_404(Team, id=team_id)
            ProjectFile.objects.filter(team_name=team.project_title).delete()
            ProjectRemarks.objects.filter(team_name=team.project_title).delete()
            ZerothReviewRemark.objects.filter(team_name=team.project_title).delete()
            FirstReviewRemark.objects.filter(team_name=team.project_title).delete()
            SecondReviewRemark.objects.filter(team_name=team.project_title).delete()
            ThirdReviewRemark.objects.filter(team_name=team.project_title).delete()
            AllocationResult.objects.filter(team_name=team.project_title).delete()
            team.delete()
            return JsonResponse({"status": "success", "message": "Team and all data deleted"})
    except Exception as e:
        return JsonResponse({"status": "error", "message": str(e)})


@hod_required
@require_POST
def hod_edit_team(request, team_id):
    try:
        team = get_object_or_404(Team, id=team_id)
        team.project_title = request.POST.get('project_title', team.project_title)
        team.domain = request.POST.get('domain', team.domain).strip().upper()
        team.student_class = request.POST.get('student_class', team.student_class)
        team.save()
        return JsonResponse({"status": "success", "message": "Team updated"})
    except Exception as e:
        return JsonResponse({"status": "error", "message": str(e)})


@hod_required
@require_POST
def hod_update_team_status(request, team_id):
    try:
        team = get_object_or_404(Team, id=team_id)
        new_status = request.POST.get('status')
        if new_status in ['pending', 'approved', 'pending_update']:
            team.status = new_status
            if new_status == 'approved':
                team.needs_update_problem = False
                team.needs_update_domain = False
                team.needs_update_members = False
                team.modification_reason = ''
            team.save()
            return JsonResponse({"status": "success", "message": f"Status: {new_status}"})
        return JsonResponse({"status": "error", "message": "Invalid status"})
    except Exception as e:
        return JsonResponse({"status": "error", "message": str(e)})


@hod_required
@require_POST
def hod_manual_allocate(request):
    try:
        team_name = request.POST.get('team_name')
        mentor_username = request.POST.get('mentor_username')
        team = get_object_or_404(Team, project_title=team_name)
        mentor = get_object_or_404(Mentor, username=mentor_username)
        AllocationResult.objects.update_or_create(
            team_name=team_name,
            defaults={
                'team_domain': team.domain or '',
                'mentor_name': mentor.name,
                'mentor_domain': mentor.primary_domain,
                'alt_domains': mentor.alternative_domains or '',
                'experience': 'Expert' if mentor.experience >= 4 else 'Beginner',
                'similarity_score': 100.0,
                'reason': 'Manually assigned by HOD'
            }
        )
        return JsonResponse({"status": "success", "message": "Allocated successfully"})
    except Exception as e:
        return JsonResponse({"status": "error", "message": str(e)})


@hod_required
@require_POST
def hod_delete_allocation(request, allocation_id):
    try:
        alloc = get_object_or_404(AllocationResult, id=allocation_id)
        alloc.delete()
        return JsonResponse({"status": "success", "message": "Allocation removed"})
    except Exception as e:
        return JsonResponse({"status": "error", "message": str(e)})


@hod_required
@require_POST
def hod_reallocate_team(request):
    try:
        team_name = request.POST.get('team_name')
        new_mentor_username = request.POST.get('new_mentor_username')
        mentor = get_object_or_404(Mentor, username=new_mentor_username)
        alloc = get_object_or_404(AllocationResult, team_name=team_name)
        alloc.mentor_name = mentor.name
        alloc.mentor_domain = mentor.primary_domain
        alloc.alt_domains = mentor.alternative_domains or ''
        alloc.experience = 'Expert' if mentor.experience >= 4 else 'Beginner'
        alloc.reason = 'Reassigned by HOD'
        alloc.save()
        return JsonResponse({"status": "success", "message": "Reallocated successfully"})
    except Exception as e:
        return JsonResponse({"status": "error", "message": str(e)})


@hod_required
@require_POST
def hod_create_announcement(request):
    try:
        hod_info = get_hod_session(request)
        title = request.POST.get('title')
        ann_type = request.POST.get('ann_type')
        target = request.POST.get('target')
        message = request.POST.get('message', '')
        circular_pdf = request.FILES.get('circular_pdf')
        if circular_pdf and not circular_pdf.name.lower().endswith(".pdf"):
            return JsonResponse({"status": "error", "message": "Circular attachment must be a PDF file."}, status=400)
        if not title or not ann_type or not target:
            return JsonResponse({"status": "error", "message": "Required fields missing"})
        announcement = Announcement.objects.create(
            title=title, ann_type=ann_type, target_role=target, message=message,
            circular_pdf=circular_pdf,
            created_by_username=hod_info['username'], created_by_name=hod_info['name']
        )
        recipient_count = build_announcement_statuses(announcement, target)
        return JsonResponse({
            "status": "success",
            "message": f"Announcement successfully created and sent to {recipient_count} recipients."
        })
    except Exception as e:
        return JsonResponse({"status": "error", "message": str(e)})


@hod_required
@require_POST
def hod_delete_announcement(request, ann_id):
    try:
        Announcement.objects.filter(id=ann_id).delete()
        return JsonResponse({"status": "success", "message": "Deleted"})
    except Exception as e:
        return JsonResponse({"status": "error", "message": str(e)})


@hod_required
@require_POST
def hod_reset_password(request):
    hod_info = get_hod_session(request)
    new_password = request.POST.get("new_password")
    confirm_password = request.POST.get("confirm_password")
    if not new_password or not confirm_password:
        return JsonResponse({"status": "error", "message": "Both fields required"})
    if new_password != confirm_password:
        return JsonResponse({"status": "error", "message": "Passwords don't match"})
    try:
        user = HOD_Login.objects.get(id=hod_info['id'])
        user.password = new_password
        user.save()
        return JsonResponse({"status": "success", "message": "Password updated"})
    except Coordinator_Login.DoesNotExist:
        return JsonResponse({"status": "error", "message": "User not found"})


@hod_required
def hod_search(request):
    query = request.GET.get('q', '').strip()
    if not query:
        return JsonResponse({"results": []})
    results = []
    students = Student.objects.filter(Q(student_id__icontains=query) | Q(name__icontains=query))[:5]
    for s in students:
        results.append({'type': 'student', 'id': s.student_id, 'name': s.name, 'url': '/hod/'})
    mentors = Mentor.objects.filter(Q(name__icontains=query) | Q(username__icontains=query) | Q(primary_domain__icontains=query))[:5]
    for m in mentors:
        results.append({'type': 'mentor', 'id': m.username, 'name': m.name, 'url': '/hod/'})
    teams = Team.objects.filter(Q(project_title__icontains=query) | Q(domain__icontains=query))[:5]
    for t in teams:
        results.append({'type': 'team', 'id': t.id, 'name': t.project_title, 'url': '/hod/'})
    return JsonResponse({"results": results, "query": query})


@hod_required
@require_POST
def hod_clear_all_data(request):
    try:
        password = request.POST.get('confirm_password')
        hod_info = get_hod_session(request)
        hod = Coordinator_Login.objects.filter(id=hod_info['id']).first()
        if not hod or hod.password != password:
            return JsonResponse({"status": "error", "message": "Invalid password"})
        with transaction.atomic():
            Annotation.objects.all().delete()
            ProjectRemarks.objects.all().delete()
            ProjectFile.objects.all().delete()
            ProjectDocument.objects.all().delete()
            ZerothReviewRemark.objects.all().delete()
            FirstReviewRemark.objects.all().delete()
            SecondReviewRemark.objects.all().delete()
            ThirdReviewRemark.objects.all().delete()
            AnnouncementStatus.objects.all().delete()
            Announcement.objects.all().delete()
            AllocationResult.objects.all().delete()
            ApprovedTeam.objects.all().delete()
            ModifyRequest.objects.all().delete()
            Team.objects.all().delete()
            Student.objects.all().delete()
            Stu_Login.objects.all().delete()
            Mentor.objects.all().delete()
            Mentor_Login.objects.all().delete()
            Coordinator_Login.objects.all().delete()
            HOD_Login.objects.exclude(id=hod_info['id']).delete()
            HOD.objects.exclude(username=hod_info['username']).delete()
            return JsonResponse({"status": "success", "message": "All data cleared. Only HOD account remains."})
    except Exception as e:
        return JsonResponse({"status": "error", "message": str(e)})


@hod_required
def hod_export_csv(request):
    import csv
    response = HttpResponse(content_type='text/csv')
    response['Content-Disposition'] = 'attachment; filename="hod_export.csv"'
    writer = csv.writer(response)
    writer.writerow(['=== STUDENTS ==='])
    writer.writerow(['Student ID', 'Name', 'CGPA', 'Class'])
    for s in Student.objects.all():
        writer.writerow([s.student_id, s.name, s.cgpa, s.clas])
    writer.writerow([])
    writer.writerow(['=== MENTORS ==='])
    writer.writerow(['Username', 'Name', 'Domain', 'Experience'])
    for m in Mentor.objects.all():
        writer.writerow([m.username, m.name, m.primary_domain, m.experience])
    writer.writerow([])
    writer.writerow(['=== TEAMS ==='])
    writer.writerow(['Project Title', 'Domain', 'Class', 'Members', 'Status'])
    for t in Team.objects.all():
        writer.writerow([t.project_title, t.domain, t.student_class, t.member_names, t.status])
    writer.writerow([])
    writer.writerow(['=== ALLOCATIONS ==='])
    writer.writerow(['Team', 'Mentor', 'Score'])
    for a in AllocationResult.objects.all():
        writer.writerow([a.team_name, a.mentor_name, a.similarity_score])
    return response

# ============================================================
# DYNAMIC CSV IMPORT
# Staff can upload existing CSV files with different headers,
# map their columns, preview the data, and then import.
# ============================================================


def _normalize_registration_id(value):
    """Convert Excel/CSV scientific notation to a plain registration-number string."""
    from decimal import Decimal, InvalidOperation

    if value is None:
        return ""
    raw = str(value).strip()
    if not raw:
        return ""
    # Keep ordinary digit strings unchanged, including leading zeroes.
    if raw.isdigit():
        return raw
    # Excel may expose numeric cells as floats or CSV may contain values such as
    # 7.11723104062E+11. Convert only numeric values that are whole numbers.
    if any(char in raw for char in (".", "e", "E")):
        try:
            number = Decimal(raw)
            if number.is_finite() and number == number.to_integral_value():
                if "e" in raw.lower():
                    # A short value such as 7.11723E+11 is already rounded by
                    # the source export; the missing digits cannot be recovered.
                    mantissa = raw.lower().split("e", 1)[0].lstrip("+-").replace(".", "")
                    if len(mantissa.lstrip("0")) < 11:
                        raise ValueError(
                            "Registration number is rounded in scientific notation. "
                            "Re-export the Excel column as Text or paste the full registration numbers before uploading."
                        )
                return format(number.quantize(Decimal("1")), "f")
        except InvalidOperation:
            pass
    return raw


def _apply_dynamic_import_row(import_type, values):
    """Validate and persist one mapped import row."""
    mode = ""
    if import_type.endswith("_new") or import_type.endswith("_existing"):
        import_type, mode = import_type.rsplit("_", 1)
    if import_type == "student":
        sid = _normalize_registration_id(values.get("student_id", ""))
        student_name = values.get("name", "").strip()
        if not sid and not student_name:
            raise ValueError("Provide a registration / roll number or student name.")
        student = Student.objects.filter(student_id=sid).first() if sid else None
        if mode == "new" and not sid:
            raise ValueError("New student imports require a registration / roll number.")
        if mode == "new" and student:
            raise ValueError("Student already exists. Choose Existing Data to update this student.")
        if mode == "existing" and sid and not student:
            raise ValueError("Student not found. Choose New Data to create this student.")
        if not sid:
            matches = Student.objects.filter(name__iexact=student_name)
            count = matches.count()
            if count == 1:
                student = matches.first()
            elif count > 1:
                raise ValueError("This name matches multiple students. Include the registration number.")
            else:
                raise ValueError("Student not found. A registration number is required to create a student.")
        if student is None:
            if not sid or not student_name:
                raise ValueError("New students require both registration number and name.")
            raw_cgpa = values.get("cgpa", "").strip()
            cgpa = float(raw_cgpa) if raw_cgpa else 0
            if not 0 <= cgpa <= 10:
                raise ValueError("CGPA must be between 0 and 10.")
            Student.objects.create(
                student_id=sid, name=student_name, cgpa=cgpa,
                clas=values.get("clas", "").strip(),
            )
            Stu_Login.objects.get_or_create(
                username=sid, defaults={"password": values.get("password") or sid},
            )
        else:
            changed = []
            if student_name:
                student.name = student_name
                changed.append("name")
            raw_cgpa = values.get("cgpa", "").strip()
            if raw_cgpa:
                cgpa = float(raw_cgpa)
                if not 0 <= cgpa <= 10:
                    raise ValueError("CGPA must be between 0 and 10.")
                student.cgpa = cgpa
                changed.append("cgpa")
            class_value = values.get("clas", "").strip()
            if class_value:
                student.clas = class_value
                changed.append("clas")
            if changed:
                student.save(update_fields=changed)
            login, created = Stu_Login.objects.get_or_create(
                username=student.student_id,
                defaults={"password": values.get("password") or student.student_id},
            )
            if values.get("password") and not created:
                login.password = values["password"]
                login.save(update_fields=["password"])
    elif import_type == "mentor":
        mentor_name = (values.get("name") or "").strip()
        if not mentor_name:
            raise ValueError("Mentor name is required.")

        # Staff IDs are generated sequentially when the uploaded sheet has no
        # username / employee-ID column. Existing generated IDs are respected,
        # so later uploads continue from the next available number.
        username = (values.get("username") or "").strip()
        existing_mentor = Mentor.objects.filter(username=username).first() if username else None
        if mode == "existing" and not username:
            existing_mentor = _find_mentor_by_normalized_name(mentor_name)
            if existing_mentor:
                username = existing_mentor.username
        if mode == "new" and existing_mentor:
            raise ValueError("Mentor already exists. Choose Existing Data to update this mentor.")
        if mode == "existing" and not existing_mentor:
            raise ValueError("Mentor not found. Map the existing username / staff ID, or use a unique mentor name.")
        if not username:
            used_numbers = []
            for existing_username in list(Mentor.objects.values_list("username", flat=True)) + list(Mentor_Login.objects.values_list("username", flat=True)):
                try:
                    number = int(str(existing_username).strip())
                    if number >= 10001:
                        used_numbers.append(number)
                except (TypeError, ValueError):
                    continue
            next_number = max(used_numbers, default=10000) + 1
            while Mentor.objects.filter(username=str(next_number)).exists() or Mentor_Login.objects.filter(username=str(next_number)).exists():
                next_number += 1
            username = str(next_number)

        duplicate_by_name = _find_mentor_by_normalized_name(mentor_name)
        if duplicate_by_name and (not existing_mentor or duplicate_by_name.username != existing_mentor.username):
            raise ValueError(f"Mentor name matches existing record '{duplicate_by_name.name}' (username {duplicate_by_name.username}). Choose Existing Data to update that mentor.")
        if mode == "new" and not (values.get("username") or "").strip() and duplicate_by_name:
            raise ValueError("A mentor with this name already exists. Choose Existing Data to update the existing mentor.")

        experience_value = (values.get("experience") or "").strip()
        experience = int(float(experience_value)) if experience_value else None
        if experience is not None and experience < 0:
            raise ValueError("Experience cannot be negative.")

        if mode == "existing":
            updates = {"name": mentor_name}
            primary_domain = (values.get("primary_domain") or "").strip()
            alternative_domains = (values.get("alternative_domains") or "").strip()
            if primary_domain:
                updates["primary_domain"] = primary_domain
            if experience is not None:
                updates["experience"] = experience
            if alternative_domains:
                updates["alternative_domains"] = alternative_domains
            Mentor.objects.filter(username=username).update(**updates)
            login = Mentor_Login.objects.filter(username=username).first()
            if login:
                login.name = mentor_name
                login_fields = ["name"]
                if (values.get("password") or "").strip():
                    login.password = values["password"].strip()
                    login_fields.append("password")
                login.save(update_fields=login_fields)
            else:
                Mentor_Login.objects.create(
                    username=username, name=mentor_name,
                    password=(values.get("password") or username),
                )
        else:
            Mentor.objects.create(
                username=username, name=mentor_name,
                primary_domain=(values.get("primary_domain") or "").strip(),
                experience=experience if experience is not None else 0,
                alternative_domains=(values.get("alternative_domains") or "").strip() or None,
            )
            Mentor_Login.objects.create(
                username=username, name=mentor_name,
                password=(values.get("password") or username),
            )
    elif import_type == "hod":
        username = (values.get("username") or "").strip()
        hod_name = (values.get("name") or "").strip()
        if not username or not hod_name:
            raise ValueError("Username and name are required.")
        existing_hod = HOD.objects.filter(username=username).first()
        if mode == "new" and existing_hod:
            raise ValueError("HOD already exists. Choose Existing Data to update this HOD.")
        if mode == "existing" and not existing_hod:
            raise ValueError("HOD not found. Choose New Data to create this HOD.")
        if mode == "existing":
            updates = {"name": hod_name}
            for field in ("department", "email", "phone"):
                field_value = (values.get(field) or "").strip()
                if field_value:
                    updates[field] = field_value
            HOD.objects.filter(username=username).update(**updates)
            login = HOD_Login.objects.filter(username=username).first()
            if login:
                login.name = hod_name
                login_fields = ["name"]
                if (values.get("password") or "").strip():
                    login.password = values["password"].strip()
                    login_fields.append("password")
                login.save(update_fields=login_fields)
            else:
                HOD_Login.objects.create(
                    username=username, name=hod_name,
                    password=(values.get("password") or username),
                )
        else:
            HOD.objects.create(
                username=username, name=hod_name,
                department=(values.get("department") or "CSE").strip(),
                email=(values.get("email") or "").strip() or None,
                phone=(values.get("phone") or "").strip() or None,
            )
            HOD_Login.objects.create(
                username=username, name=hod_name,
                password=(values.get("password") or username),
            )
    elif import_type in ("team_new", "team_existing"):
        title = (values.get("project_title") or "").strip()
        leader_id = _normalize_registration_id(values.get("leader_id", ""))
        members = ", ".join(_normalize_registration_id(item) for item in (values.get("members") or "").split(",") if item.strip())
        member_names = (values.get("member_names") or "").strip()
        if not title or not leader_id or not members or not member_names:
            raise ValueError("Project title, team leader, member IDs and member names are required.")
        if len(title) > 255:
            raise ValueError("Project title exceeds the 255-character limit.")
        member_ids = list(dict.fromkeys(
            _normalize_registration_id(item)
            for item in members.split(",") if item.strip()
        ))
        saved_student_ids = set(
            Student.objects.filter(student_id__in=member_ids).values_list("student_id", flat=True)
        )
        missing_student_ids = [student_id for student_id in member_ids if student_id not in saved_student_ids]
        if missing_student_ids:
            preview = ", ".join(missing_student_ids[:8])
            suffix = "…" if len(missing_student_ids) > 8 else ""
            raise ValueError(
                "These team members are not in the Student database: " + preview + suffix +
                ". Import student records first, then create or update the team."
            )
        matches = list(Team.objects.filter(project_title__iexact=title)[:2])
        if len(matches) > 1:
            raise ValueError("Multiple teams already use this project title; resolve duplicates first.")
        existing = matches[0] if matches else None
        if import_type == "team_new" and existing:
            raise ValueError("Team already exists. Choose Existing Data to update its roster.")
        if import_type == "team_existing" and not existing:
            raise ValueError("Team not found. Choose New Data to create this team.")
        student_class = (values.get("student_class") or "").strip()
        if not student_class:
            first_student = Student.objects.filter(student_id=leader_id).first()
            student_class = first_student.clas if first_student and first_student.clas else ""
        if existing:
            existing.leader_id = leader_id
            existing.members = members
            existing.member_names = member_names
            existing.student_class = student_class or existing.student_class
            if values.get("domain"):
                existing.domain = values["domain"]
            existing.save(update_fields=["leader_id", "members", "member_names", "student_class", "domain"])
        else:
            Team.objects.create(
                project_title=title, leader_id=leader_id, members=members,
                member_names=member_names, student_class=student_class,
                domain=values.get("domain") or "",
            )
    elif import_type in ("allocation", "allocation_new", "allocation_existing"):
        # Four-stage import pipeline: students -> team formation -> mentor
        # resolution -> allocation. Each project is processed once per batch.
        team_name = (values.get("team_name") or "").strip()
        mentor_value = (values.get("mentor") or "").strip()
        if not team_name or not mentor_value:
            raise ValueError("Project title and assigned mentor are required.")

        mode = mode or "new"
        existing_team_for_mode = Team.objects.filter(project_title__iexact=team_name).first()
        current_allocation = AllocationResult.objects.filter(
            team_name__iexact=existing_team_for_mode.project_title if existing_team_for_mode else team_name
        ).first()
        if mode == "new" and current_allocation:
            raise ValueError("Team already has an allocation. Existing allocation was kept; choose Existing Data to update it.")
        if mode == "existing" and not current_allocation:
            raise ValueError("This team has no saved allocation. Choose New Data to create its first allocation.")
        try:
            student_rows = json.loads(values.get("student_rows") or "[]")
        except (TypeError, ValueError):
            student_rows = []
        unique_members = {}
        for member in student_rows:
            sid = _normalize_registration_id(member.get("student_id", ""))
            name = str(member.get("name") or "").strip()
            if sid:
                unique_members.setdefault(sid, {"student_id": sid, "name": name, "clas": str(member.get("clas") or "").strip()})

        # STEP 1 — check students. Existing registration numbers are reused;
        # only missing students are created in New Data mode.
        for sid, member in unique_members.items():
            student = Student.objects.filter(student_id=sid).first()
            if student:
                continue
            if mode == "existing":
                raise ValueError("Student " + sid + " is not in the database. Existing Data only updates saved records.")
            if not member["name"]:
                raise ValueError("New student " + sid + " has no name in the file.")
            raw_cgpa = member.get("cgpa", "")
            cgpa = float(raw_cgpa) if raw_cgpa else 0
            if not 0 <= cgpa <= 10:
                raise ValueError("CGPA for student " + sid + " must be between 0 and 10.")
            Student.objects.create(
                student_id=sid, name=member["name"], cgpa=cgpa,
                clas=member["clas"],
            )
            Stu_Login.objects.get_or_create(username=sid, defaults={"password": sid})

        # STEP 2 — check / form the project team. The first distinct student
        # in the file becomes the leader. Existing teams are never duplicated.
        teams = list(Team.objects.filter(project_title__iexact=team_name)[:2])
        if len(teams) > 1:
            raise ValueError("Duplicate Team records use this project title. Resolve them before allocation.")
        team = teams[0] if teams else None
        if team is None:
            if mode == "existing":
                raise ValueError("Team '" + team_name + "' is not in the database. Existing Data cannot create a new team.")
            if not unique_members:
                raise ValueError("No student registration numbers were mapped. Add student columns or create the team first.")
            member_ids = list(unique_members.keys())
            member_names = [unique_members[sid]["name"] for sid in member_ids]
            if any(not name for name in member_names):
                raise ValueError("Every new team member needs a student name.")
            first_member = unique_members[member_ids[0]]
            team = Team.objects.create(
                project_title=team_name,
                leader_id=member_ids[0],
                members=", ".join(member_ids),
                member_names=", ".join(member_names),
                student_class=first_member["clas"] or "",
                domain=values.get("team_domain") or "",
            )
        elif mode == "existing" and unique_members:
            # Existing mode updates the roster only when the spreadsheet
            # explicitly contains member data; saved mentor allocations remain.
            member_ids = list(unique_members.keys())
            member_names = [unique_members[sid]["name"] for sid in member_ids]
            if any(not name for name in member_names):
                raise ValueError("A mapped team member has no name.")
            team.leader_id = member_ids[0]
            team.members = ", ".join(member_ids)
            team.member_names = ", ".join(member_names)
            if values.get("team_domain"):
                team.domain = values["team_domain"]
            team.save(update_fields=["leader_id", "members", "member_names", "domain"])

        if not team.leader_id or not team.members or not team.member_names:
            raise ValueError("Team '" + team_name + "' has no complete roster. Add student columns to the file or complete Team Formation first.")
        team_member_ids = list(dict.fromkeys(
            _normalize_registration_id(item) for item in (team.members or "").split(",") if item.strip()
        ))
        saved_student_ids = set(
            Student.objects.filter(student_id__in=team_member_ids).values_list("student_id", flat=True)
        )
        missing_student_ids = [sid for sid in team_member_ids if sid not in saved_student_ids]
        if missing_student_ids:
            raise ValueError("Student records missing for this team: " + ", ".join(missing_student_ids[:8]))

        # STEP 3 — resolve the mentor using username first, then the shared
        # normalized-name rule. Honorifics and token order are ignored, but
        # every initial is retained (so 'Sakthivel A S' remains different).
        mentor_username = (values.get("mentor_username") or "").strip()
        mentor = Mentor.objects.filter(username__iexact=mentor_username).first() if mentor_username else None
        if not mentor:
            mentor_key = _mentor_name_key(mentor_value)
            mentor_matches = [
                item for item in Mentor.objects.all().only(
                    "id", "username", "name", "primary_domain", "experience", "alternative_domains"
                ) if _mentor_name_key(item.name) == mentor_key
            ]
            if len(mentor_matches) > 1:
                raise ValueError("More than one saved mentor matches '" + mentor_value + "'. Resolve the duplicate mentor records first.")
            mentor = mentor_matches[0] if mentor_matches else None
        if mentor is None:
            if mode == "existing":
                raise ValueError("Mentor '" + mentor_value + "' is not in the database. Existing Data cannot create a mentor.")
            used_numbers = []
            for existing_username in list(Mentor.objects.values_list("username", flat=True)) + list(Mentor_Login.objects.values_list("username", flat=True)):
                try:
                    number = int(str(existing_username).strip())
                    if number >= 10001:
                        used_numbers.append(number)
                except (TypeError, ValueError):
                    continue
            next_number = max(used_numbers, default=10000) + 1
            while Mentor.objects.filter(username=str(next_number)).exists() or Mentor_Login.objects.filter(username=str(next_number)).exists():
                next_number += 1
            mentor = Mentor.objects.create(
                username=str(next_number), name=mentor_value,
                primary_domain=values.get("mentor_domain") or "",
                experience=max(0, int(float(values.get("experience") or 0))),
                alternative_domains=values.get("alt_domains") or None,
            )
            Mentor_Login.objects.get_or_create(
                username=str(next_number), defaults={"name": mentor_value, "password": str(next_number)}
            )

        # STEP 4 — save the assignment only after all three checks pass.
        try:
            score = float(values.get("similarity_score") or 0)
        except (TypeError, ValueError):
            raise ValueError("Similarity score must be numeric.")
        AllocationResult.objects.update_or_create(
            team_name=team.project_title,
            defaults={
                "team_domain": values.get("team_domain") or team.domain or "",
                "mentor_name": mentor.name,
                "mentor_domain": values.get("mentor_domain") or mentor.primary_domain or "",
                "alt_domains": values.get("alt_domains") or mentor.alternative_domains or "",
                "experience": values.get("experience") or str(mentor.experience),
                "similarity_score": score,
                "reason": values.get("reason") or "Imported through four-step mentor allocation",
            },
        )
    else:
        raise ValueError("Unsupported import type.")

def dynamic_csv_import(request, import_type):
    import csv
    import io
    import re
    from django.db import transaction

    configs = {
        "student": {
            "label": "Students",
            "fields": ["student_id", "name", "cgpa", "clas", "password"],
            "required": [],
            "required_any": ["student_id", "name"],
            "aliases": {
                # Registration/roll identifiers take priority over generic
                # 'Student_Id' headings, which some college sheets use for section codes.
                "student_id": ["registration number", "register number", "register no", "reg no", "regno", "roll number", "roll no", "rollno", "admission no", "student_id", "student id"],
                "name": ["name", "student name", "full name", "candidate name"],
                "cgpa": ["cgpa", "gpa", "grade point", "grade point average"],
                "clas": ["class", "clas", "section", "section code", "student section", "department", "branch", "course"],
                "password": ["password", "login password", "default password"],
            },
        },
        "mentor": {
            "label": "Mentors",
            "fields": ["username", "name", "primary_domain", "experience", "alternative_domains", "password"],
            "required": ["name"],
            "aliases": {
                "username": ["username", "staff id", "staff code", "employee id", "faculty id", "email", "user id"],
                "name": ["name", "mentor name", "staff name", "faculty name", "full name", "guide", "guide name", "project guide", "assigned guide"],
                "primary_domain": ["primary domain", "domain", "specialization", "specialisation", "area", "expertise"],
                "experience": ["experience", "years experience", "years of experience", "exp"],
                "alternative_domains": ["alternative domains", "other domains", "secondary domain", "additional expertise"],
                "password": ["password", "login password", "default password"],
            },
        },
        "hod": {
            "label": "HODs",
            "fields": ["username", "name", "department", "email", "phone", "password"],
            "required": ["username", "name"],
            "aliases": {
                "username": ["username", "staff id", "staff code", "employee id", "hod id", "faculty id", "email", "user id"],
                "name": ["name", "hod name", "staff name", "faculty name", "full name"],
                "department": ["department", "dept", "branch"],
                "email": ["email", "email id", "mail"],
                "phone": ["phone", "mobile", "mobile number", "contact"],
                "password": ["password", "login password", "default password"],
            },
        },
        "team": {
            "label": "Team rosters",
            "fields": ["project_title", "student_id", "student_name", "student_class", "domain"],
            "required": ["project_title", "student_id", "student_name"],
            "aliases": {
                "project_title": ["project title", "project name", "title", "project"],
                "student_id": ["registration number", "register number", "register no", "reg no", "roll number", "roll no", "student id", "student_id"],
                "student_name": ["student name", "name", "member name", "full name"],
                "student_class": ["class", "section", "department", "branch", "student class"],
                "domain": ["domain", "project domain", "specialization", "specialisation"],
            },
        },
        "allocation": {
            "label": "Mentor allocations",
            "fields": ["team_name", "student_id", "student_name", "student_cgpa", "student_class", "team_domain", "mentor", "mentor_username", "mentor_domain", "alt_domains", "experience", "similarity_score", "reason"],
            "required": ["team_name", "mentor"],
            "aliases": {
                "team_name": ["team", "team name", "project", "project name", "project title", "project title/name", "project topic", "title"],
                "student_id": ["registration number", "register number", "register no", "reg no", "regno", "roll number", "roll no", "student id", "student_id"],
                "student_name": ["student name", "member name", "name", "full name"],
                "student_cgpa": ["cgpa", "gpa", "grade point", "grade point average"],
                "student_class": ["class", "section", "department", "branch", "student class"],
                "team_domain": ["team domain", "project domain", "domain"],
                "mentor": ["mentor", "mentor name", "staff", "staff name", "faculty", "faculty name", "allocated mentor", "assigned mentor", "allotted mentor", "mentor allotted", "allocated faculty", "assigned faculty", "guide", "guide name", "project guide"],
                "mentor_username": ["mentor username", "mentor id", "mentor code", "staff id", "employee id", "faculty id"],
                "mentor_domain": ["mentor domain", "specialization", "specialisation"],
                "alt_domains": ["alternative domains", "other domains", "alt domains"],
                "experience": ["experience", "years experience"],
                "similarity_score": ["similarity score", "score", "match score"],
                "reason": ["reason", "remarks", "comments"],
            },
        },
    }

    if import_type not in configs:
        return HttpResponse("Unknown import type", status=404)
    if not request.session.get("coordinator_id"):
        messages.error(request, "Please log in as coordinator to import data.")
        return redirect("login")

    config = configs[import_type]
    team_mode = request.GET.get("mode", "new") if import_type in ("student", "mentor", "hod", "team", "allocation") else ""
    if team_mode not in ("new", "existing"):
        team_mode = "new" if import_type in ("student", "mentor", "hod", "team", "allocation") else ""
    session_key = "dynamic_csv_" + import_type + ("_" + team_mode if team_mode else "")
    # Every visit from the New / Existing choice starts a genuinely fresh upload.
    # This prevents a previously selected file or mapping from reappearing.
    if request.method == "GET" and request.GET.get("fresh") == "1":
        old_state = request.session.get(session_key, {})
        old_job_id = old_state.get("job_id")
        if old_job_id:
            ImportJob.objects.filter(
                pk=old_job_id,
                created_by=str(request.session.get("coordinator_id")),
                status="draft",
            ).delete()
        request.session.pop(session_key, None)
        request.session.modified = True
    state = request.session.get(session_key, {})
    # Existing Data resumes the last staged file for this import type. If the
    # coordinator uploaded a file under New Data and then realised it was an
    # update file, carry that same staged upload into Existing Data instead of
    # forcing another file selection. A previously staged Existing Data job
    # always takes priority and is never replaced.
    if request.method == "GET" and team_mode == "existing" and not state:
        new_session_key = "dynamic_csv_" + import_type + "_new"
        new_state = request.session.get(new_session_key, {})
        new_job_id = new_state.get("job_id")
        if new_job_id and new_state.get("step") in ("map", "preview"):
            resumable_job = ImportJob.objects.filter(
                pk=new_job_id,
                created_by=str(request.session.get("coordinator_id")),
                status="draft",
            ).first()
            if resumable_job:
                resumable_job.import_type = import_type + "_existing"
                resumable_job.save(update_fields=["import_type", "updated_at"])
                state = dict(new_state)
                request.session[session_key] = state
                request.session.pop(new_session_key, None)
                request.session.modified = True
    # A completed job belongs to the previous upload. Do not show its result as
    # soon as the coordinator selects this import type/mode again.
    if request.method == "GET" and state.get("job_id") and state.get("step") == "processing":
        previous_job = ImportJob.objects.filter(
            pk=state.get("job_id"),
            created_by=str(request.session.get("coordinator_id")),
        ).first()
        if previous_job and previous_job.status == "completed":
            request.session.pop(session_key, None)
            state = {}
            request.session.modified = True
    # Keep staged workbook data in TiDB, not the Render instance's temporary disk
    # or the browser session. Reload it only while the coordinator is mapping it.
    staged_job = None
    staged_id = state.get("job_id")
    if staged_id and state.get("step") in ("map", "preview"):
        staged_job = ImportJob.objects.filter(
            pk=staged_id, created_by=str(request.session.get("coordinator_id")),
            status="draft",
        ).first()
        if staged_job:
            state["rows"] = json.loads(staged_job.payload)
        else:
            state["rows"] = []
    error = None
    success = None
    imported = 0
    skipped = 0
    row_errors = []

    if request.method == "POST":
        action = request.POST.get("action")

        if action == "cancel":
            draft_id = state.get("job_id")
            if draft_id:
                ImportJob.objects.filter(
                    pk=draft_id, created_by=str(request.session.get("coordinator_id")),
                    status="draft",
                ).delete()
            request.session.pop(session_key, None)
            return redirect(reverse("coordinator_upload_choice") + "?kind=" + import_type)

        if action == "upload":
            uploaded = request.FILES.get("file")
            filename = uploaded.name.lower() if uploaded else ""
            if not uploaded or not filename.endswith((".csv", ".xlsx")):
                error = "Please choose a .csv or .xlsx file."
            else:
                try:
                    if filename.endswith(".xlsx"):
                        import openpyxl
                        # Use Django's uploaded temporary file directly; avoid
                        # copying the complete workbook into a second in-memory buffer.
                        uploaded.seek(0)
                        workbook = openpyxl.load_workbook(
                            uploaded.file,
                            read_only=True,
                            data_only=True,
                        )
                        # Read every worksheet, not only the active one. Rows from
                        # different sheets are later upserted by registration number,
                        # so a second sheet can add CGPA/class without duplicating a student.
                        rows = []
                        headers = []
                        sheet_names = []
                        for worksheet in workbook.worksheets:
                            sheet_rows = worksheet.iter_rows(values_only=True)
                            first_row = next(sheet_rows, None)
                            sheet_headers = [str(value).strip() if value is not None else "" for value in (first_row or ())]
                            while sheet_headers and not sheet_headers[-1]:
                                sheet_headers.pop()
                            if not sheet_headers or not any(sheet_headers):
                                continue
                            sheet_names.append(worksheet.title)
                            for header in sheet_headers:
                                if header and header not in headers:
                                    headers.append(header)
                            for excel_row in sheet_rows:
                                cleaned = {}
                                for index, header in enumerate(sheet_headers):
                                    if header:
                                        value = excel_row[index] if index < len(excel_row) else None
                                        cleaned[header] = "" if value is None else str(value).strip()
                                if any(str(value or "").strip() for value in cleaned.values()):
                                    rows.append(cleaned)
                                if len(rows) > 1000:
                                    raise ValueError("Please split workbooks into batches of 1,000 data rows or fewer.")
                        if not rows:
                            raise ValueError("No worksheets with column headers and data rows were found.")
                        # For student files, combine differently named but recognised
                        # columns (for example 'Roll No' and 'Register Number') into
                        # one selectable source column across all worksheets.
                        if import_type == "student":
                            def header_key(value):
                                return re.sub(r"[^a-z0-9]", "", value.lower())
                            for field in config["fields"]:
                                ordered_aliases = config["aliases"].get(field, [field])
                                matching_headers = [
                                    h for alias in ordered_aliases for h in headers
                                    if header_key(h) == header_key(alias)
                                ]
                                if matching_headers:
                                    combined_header = "Auto-combined: " + field.replace("_", " ").title()
                                    headers.append(combined_header)
                                    for row in rows:
                                        row[combined_header] = next(
                                            (row.get(source, "") for source in matching_headers if row.get(source, "")),
                                            "",
                                        )
                        workbook.close()
                        file_type = "Excel (.xlsx) — " + ", ".join(sheet_names)
                    else:
                        raw = uploaded.read().decode("utf-8-sig")
                        sample = raw[:4096]
                        try:
                            dialect = csv.Sniffer().sniff(sample, delimiters=",;\\t|")
                        except csv.Error:
                            dialect = csv.excel
                        reader = csv.DictReader(io.StringIO(raw), dialect=dialect)
                        headers = [str(h).strip() for h in (reader.fieldnames or []) if h]
                        rows = []
                        for row in reader:
                            cleaned = {str(k).strip(): (v.strip() if isinstance(v, str) else v) for k, v in row.items() if k is not None}
                            if any(str(value or "").strip() for value in cleaned.values()):
                                rows.append(cleaned)
                            if len(rows) > 1000:
                                raise ValueError("Please split files into batches of 1,000 rows or fewer.")
                        file_type = "CSV"
                    if not headers or not rows:
                        raise ValueError("The uploaded file has no column headers or data rows.")
                    def header_key(value):
                        return re.sub(r"[^a-z0-9]", "", value.lower())
                    suggestions = {}
                    for field in config["fields"]:
                        ordered_aliases = config["aliases"].get(field, [field])
                        combined_header = "Auto-combined: " + field.replace("_", " ").title()
                        suggested_header = next(
                            (h for alias in ordered_aliases for h in headers if header_key(h) == header_key(alias)),
                            "",
                        )
                        suggestions[field] = combined_header if combined_header in headers else suggested_header
                    previous_job_id = state.get("job_id")
                    if previous_job_id:
                        ImportJob.objects.filter(
                            pk=previous_job_id, created_by=str(request.session.get("coordinator_id")),
                            status="draft",
                        ).delete()
                    staged_job = ImportJob.objects.create(
                        import_type=(import_type + "_" + team_mode if team_mode else import_type),
                        created_by=str(request.session.get("coordinator_id")),
                        payload=json.dumps(rows, ensure_ascii=False),
                        mapping=json.dumps(suggestions, ensure_ascii=False),
                        total_rows=len(rows),
                        status="draft",
                    )
                    state = {
                        "headers": headers, "mapping": suggestions,
                        "file_type": file_type, "job_id": staged_job.pk,
                        "step": "map", "rows": rows,
                    }
                    request.session[session_key] = {k: v for k, v in state.items() if k != "rows"}
                    request.session.modified = True
                except Exception as exc:
                    error = str(exc)

        elif action == "preview":
            if not state.get("rows"):
                error = "Upload a CSV or XLSX file first."
            else:
                mapping = {field: request.POST.get("column_" + field, "") for field in config["fields"]}
                missing = [field for field in config["required"] if not mapping.get(field)]
                identity_options = config.get("required_any", [])
                has_identity = not identity_options or any(mapping.get(field) for field in identity_options)
                if missing:
                    error = "Please map these required fields: " + ", ".join(missing)
                elif import_type == "student" and team_mode == "new" and (not mapping.get("student_id") or not mapping.get("name")):
                    error = "New Data requires both Registration / Roll Number and Student Name. Existing records will not be updated in New Data mode."
                elif not has_identity:
                    error = "Map the existing record identifier: Registration / Roll Number or Student Name for students."
                else:
                    # A source column may intentionally feed multiple destination
                    # fields, e.g. registration number as both username and password.
                    state["mapping"] = mapping
                    state["step"] = "preview"
                    if staged_job:
                        staged_job.mapping = json.dumps(mapping, ensure_ascii=False)
                        staged_job.save(update_fields=["mapping", "updated_at"])
                    request.session[session_key] = {k: v for k, v in state.items() if k != "rows"}
                    request.session.modified = True

        elif action == "import":
            mapping = state.get("mapping", {})
            identity_options = config.get("required_any", [])
            has_identity = not identity_options or any(mapping.get(x) for x in identity_options)
            rows = state.get("rows", [])
            existing_job = ImportJob.objects.filter(
                pk=state.get("job_id"),
                created_by=str(request.session.get("coordinator_id")),
            ).first() if state.get("job_id") else None
            if existing_job and existing_job.status in ("queued", "processing", "completed"):
                state["step"] = "processing"
                request.session[session_key] = {k: v for k, v in state.items() if k != "rows"}
                request.session.modified = True
            elif not rows or not all(mapping.get(x) for x in config["required"]) or not has_identity:
                error = "Please upload a file and map the required identity columns first."
            else:
                job = ImportJob.objects.filter(
                    pk=state.get("job_id"),
                    created_by=str(request.session.get("coordinator_id")),
                    status="draft",
                ).first()
                if not job:
                    error = "The staged upload has expired. Please upload the file again."
                else:
                    if import_type == "mentor":
                        # Guide/mentor names are often entered only once for a
                        # project block; the remaining student rows have blank
                        # guide cells. Import only actual named mentors and avoid
                        # creating duplicate accounts for the same guide.
                        source_rows = json.loads(job.payload)
                        name_column = mapping.get("name", "")
                        username_column = mapping.get("username", "")
                        unique_mentors = {}
                        for source in source_rows:
                            mentor_name = str(source.get(name_column, "") or "").strip() if name_column else ""
                            if not mentor_name:
                                continue
                            supplied_username = str(source.get(username_column, "") or "").strip() if username_column else ""
                            identity = supplied_username.casefold() if supplied_username else mentor_name.casefold()
                            unique_mentors.setdefault(identity, source)
                        if not unique_mentors:
                            error = "No mentor names were found. Map the Guide / Mentor Name column and check that it contains names."
                        else:
                            source_rows = list(unique_mentors.values())
                            job.payload = json.dumps(source_rows, ensure_ascii=False)
                            job.total_rows = len(source_rows)
                    if not error and import_type == "team":
                        source_rows = json.loads(job.payload)
                        grouped = {}
                        active_title = ""
                        for source in source_rows:
                            title_value = str(source.get(mapping.get("project_title", ""), "") or "").strip()
                            if title_value:
                                active_title = title_value
                            student_id = _normalize_registration_id(source.get(mapping.get("student_id", ""), ""))
                            student_name = str(source.get(mapping.get("student_name", ""), "") or "").strip()
                            if not active_title or not student_id or not student_name:
                                continue
                            group = grouped.setdefault(active_title, {
                                "project_title": active_title, "student_ids": [],
                                "student_names": [], "student_class": "", "domain": "",
                            })
                            if student_id not in group["student_ids"]:
                                group["student_ids"].append(student_id)
                                group["student_names"].append(student_name)
                            class_value = str(source.get(mapping.get("student_class", ""), "") or "").strip()
                            domain_value = str(source.get(mapping.get("domain", ""), "") or "").strip()
                            if class_value and not group["student_class"]:
                                group["student_class"] = class_value
                            if domain_value and not group["domain"]:
                                group["domain"] = domain_value
                        if not grouped:
                            error = "No complete team rows found. Map project title, registration number and student name."
                        else:
                            aggregated = [{
                                "project_title": g["project_title"],
                                "leader_id": g["student_ids"][0],
                                "members": ", ".join(g["student_ids"]),
                                "member_names": ", ".join(g["student_names"]),
                                "student_class": g["student_class"],
                                "domain": g["domain"],
                            } for g in grouped.values()]
                            job.payload = json.dumps(aggregated, ensure_ascii=False)
                            job.total_rows = len(aggregated)
                            mapping = {field: field for field in aggregated[0].keys()}
                    elif not error and import_type == "allocation":
                        # Build one compact pipeline item per project. Student rows
                        # are retained so the importer can validate/create students,
                        # form the team, resolve the mentor, and save the allocation.
                        source_rows = json.loads(job.payload)
                        grouped_allocations = {}
                        active_title = ""
                        active_mentor = ""
                        for source in source_rows:
                            title_value = str(source.get(mapping.get("team_name", ""), "") or "").strip()
                            mentor_value = str(source.get(mapping.get("mentor", ""), "") or "").strip()
                            if title_value and title_value.casefold() != active_title.casefold():
                                active_title = title_value
                                active_mentor = ""
                            if mentor_value:
                                active_mentor = mentor_value
                            if not active_title:
                                continue
                            group_key = " ".join(active_title.split()).casefold()
                            current = grouped_allocations.setdefault(group_key, {
                                "team_name": active_title, "mentor": active_mentor,
                                "mentor_username": "", "team_domain": "", "mentor_domain": "",
                                "alt_domains": "", "experience": "", "similarity_score": "",
                                "reason": "", "student_rows": [],
                            })
                            if active_mentor:
                                if current["mentor"] and _mentor_name_key(current["mentor"]) != _mentor_name_key(active_mentor):
                                    error = "Project '" + active_title + "' has more than one assigned mentor. Keep one mentor per project."
                                    break
                                current["mentor"] = active_mentor
                            for optional_field in ("mentor_username", "team_domain", "mentor_domain", "alt_domains", "experience", "similarity_score", "reason"):
                                source_column = mapping.get(optional_field, "")
                                value = str(source.get(source_column, "") or "").strip() if source_column else ""
                                if value and not current[optional_field]:
                                    current[optional_field] = value
                            student_id_column = mapping.get("student_id", "")
                            student_name_column = mapping.get("student_name", "")
                            student_id = _normalize_registration_id(source.get(student_id_column, "")) if student_id_column else ""
                            student_name = str(source.get(student_name_column, "") or "").strip() if student_name_column else ""
                            if student_id or student_name:
                                current["student_rows"].append({
                                    "student_id": student_id, "name": student_name,
                                    "clas": str(source.get(mapping.get("student_class", ""), "") or "").strip()
                                        if mapping.get("student_class") else "",
                                    "cgpa": str(source.get(mapping.get("student_cgpa", ""), "") or "").strip()
                                        if mapping.get("student_cgpa") else "",
                                })
                        if not grouped_allocations:
                            error = "No project/team rows found. Map Project Title or Team Name and Assigned Mentor."
                        else:
                            aggregated = []
                            for group in grouped_allocations.values():
                                unique_members = {}
                                for member in group.pop("student_rows"):
                                    if member["student_id"]:
                                        unique_members.setdefault(member["student_id"], member)
                                group["student_rows"] = json.dumps(list(unique_members.values()), ensure_ascii=False)
                                aggregated.append(group)
                            job.payload = json.dumps(aggregated, ensure_ascii=False)
                            job.total_rows = len(aggregated)
                            mapping = {field: field for field in aggregated[0].keys()}
                    if not error:
                        job.mapping = json.dumps(mapping, ensure_ascii=False)
                        job.status = "queued"
                        job.save(update_fields=["payload", "total_rows", "mapping", "status", "updated_at"])
                        state["step"] = "processing"
                        state.pop("rows", None)
                        request.session[session_key] = {k: v for k, v in state.items() if k != "rows"}
                        request.session.modified = True

        elif action == "process_batch":
            job_id = request.POST.get("job_id")
            job = get_object_or_404(
                ImportJob,
                pk=job_id,
                created_by=str(request.session.get("coordinator_id")),
            )
            if job.status == "completed":
                return JsonResponse({
                    "status": job.status, "done": True, "total": job.total_rows,
                    "processed": job.next_row, "imported": job.imported,
                    "skipped": job.skipped, "errors": json.loads(job.errors),
                })
            rows = json.loads(job.payload)
            mapping = json.loads(job.mapping)
            start_index = job.next_row
            # TiDB round-trips are comparatively slow on the free web instance.
            # Keep each synchronous request comfortably below Gunicorn's 30s timeout.
            end_index = min(start_index + 4, job.total_rows)
            errors = json.loads(job.errors)
            batch_imported = 0
            batch_skipped = 0
            with transaction.atomic():
                for row_index in range(start_index, end_index):
                    row = rows[row_index]
                    values = {
                        field: str(row.get(column, "") or "").strip()
                        for field, column in mapping.items() if column
                    }
                    try:
                        with transaction.atomic():
                            _apply_dynamic_import_row(job.import_type, values)
                        batch_imported += 1
                    except Exception as exc:
                        batch_skipped += 1
                        if len(errors) < 200:
                            errors.append("Row " + str(row_index + 2) + ": " + str(exc))
                job.next_row = end_index
                job.imported += batch_imported
                job.skipped += batch_skipped
                job.errors = json.dumps(errors, ensure_ascii=False)
                job.status = "completed" if end_index >= job.total_rows else "processing"
                update_fields = [
                    "next_row", "imported", "skipped", "errors", "status", "updated_at",
                ]
                # The detailed source rows are no longer needed after completion.
                # Keep only the summary and row errors to minimise retained student data.
                if job.status == "completed":
                    job.payload = "[]"
                    job.mapping = "{}"
                    update_fields.extend(["payload", "mapping"])
                job.save(update_fields=update_fields)
            return JsonResponse({
                "status": job.status, "done": job.status == "completed",
                "total": job.total_rows, "processed": job.next_row,
                "imported": job.imported, "skipped": job.skipped,
                "errors": errors[-5:],
            })

    state = request.session.get(session_key, state)
    # Rehydrate staged rows from the database for mapping and preview screens.
    current_job_id = state.get("job_id")
    if current_job_id and state.get("step") in ("map", "preview"):
        current_job = ImportJob.objects.filter(
            pk=current_job_id, created_by=str(request.session.get("coordinator_id")),
            status="draft",
        ).first()
        state["rows"] = json.loads(current_job.payload) if current_job else []
    job_info = None
    job_id = state.get("job_id")
    if job_id and state.get("step") == "processing":
        job_info = ImportJob.objects.filter(
            pk=job_id, created_by=str(request.session.get("coordinator_id"))
        ).first()
    job_info_errors = []
    if job_info and job_info.errors:
        try:
            job_info_errors = json.loads(job_info.errors)
        except (TypeError, ValueError):
            job_info_errors = [str(job_info.errors)]
    headers = state.get("headers", [])
    mapping = state.get("mapping", {})
    preview_rows = state.get("rows", [])[:8]
    mapped_fields = [
        {"field": field, "selected": mapping.get(field, ""), "required": field in config["required"]}
        for field in config["fields"]
    ]
    preview_headers = [field for field in config["fields"] if mapping.get(field)]
    preview_table = [
        [row.get(mapping[field], "") for field in preview_headers]
        for row in preview_rows
    ]
    return render(request, "coordinator/dynamic_csv_import.html", {
        "import_type": import_type,
        "import_label": config["label"],
        "mapped_fields": mapped_fields,
        "headers": headers,
        "mapping": mapping,
        "preview_headers": preview_headers,
        "preview_table": preview_table,
        "preview_rows": preview_rows,
        "step": state.get("step", "map" if headers else "upload"),
        "error": error,
        "success": success,
        "imported": imported,
        "skipped": skipped,
        "row_errors": row_errors[:20],
        "job_id": job_id,
        "job_info": job_info,
        "job_info_errors": job_info_errors,
        "back_url": "coordinator_upload_choice",
        "upload_mode": team_mode,
        "upload_mode_label": "New Data — add records only" if team_mode == "new" else "Existing Data — update matching records only",
    })


def coordinator_upload_choice(request):
    """Show one New Data / Existing Data choice for the selected import type."""
    if not request.session.get("coordinator_id"):
        return redirect("login")
    kind = request.GET.get("kind", "team").strip().lower()
    labels = {"team": "Team Roster", "student": "Students", "mentor": "Mentors", "hod": "HODs", "allocation": "Mentor Allocation"}
    if kind not in labels:
        kind = "team"
    return render(request, "coordinator/upload_choice.html", {
        "upload_kind": kind,
        "upload_title": labels[kind],
    })



def coordinator_allocation_upload_choice(request):
    """Show New Data / Existing Data choices before importing mentor allocations."""
    if not request.session.get("coordinator_id"):
        return redirect("login")
    return redirect(reverse("coordinator_upload_choice") + "?kind=allocation")


def coordinator_master_upload_choice(request, import_type):
    """Choose create-only or update-only mode for student, mentor and HOD imports."""
    if not request.session.get("coordinator_id"):
        return redirect("login")
    labels = {"student": "Students", "mentor": "Mentors", "hod": "HODs"}
    if import_type not in labels:
        return redirect("coordinator_dashboard")
    return redirect(reverse("coordinator_upload_choice") + "?kind=" + import_type)


def coordinator_import_csv(request):
    """Single coordinator entry point for all CSV/XLSX import workflows."""
    if not request.session.get("coordinator_id"):
        return redirect("login")
    if request.method == "POST":
        import_type = request.POST.get("import_type", "").strip()
        mode = request.POST.get("mode", "").strip()
        routes = {
            "student": "upload_student_csv",
            "mentor": "upload_mentor_csv",
            "hod": "upload_hod_csv",
            "team": "upload_team_roster",
            "allocation": "upload_allocations_csv",
        }
        if import_type not in routes or mode not in ("new", "existing"):
            messages.error(request, "Select a valid import type and data mode.")
            return redirect("coordinator_dashboard")
        return redirect(reverse(routes[import_type]) + "?mode=" + mode)
    return redirect("coordinator_dashboard")
