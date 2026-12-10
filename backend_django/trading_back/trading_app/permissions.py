"""Access tiers from the project proposal: Retail Trader, Premium Quant Analyst, System Admin."""
from rest_framework.permissions import BasePermission


class IsPremium(BasePermission):
    """Premium Quant Analysts and System Admins: ML tools and the RAG interface."""
    message = 'This feature needs a Premium Quant Analyst account.'

    def has_permission(self, request, view):
        u = request.user
        return bool(u and u.is_authenticated and u.is_premium)


class IsSystemAdmin(BasePermission):
    """System Admins: document ingestion, signal loop, role changes."""
    message = 'Only System Admins can do this.'

    def has_permission(self, request, view):
        u = request.user
        return bool(u and u.is_authenticated and u.is_system_admin)
