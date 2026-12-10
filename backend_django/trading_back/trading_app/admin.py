from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from .models import User, Transaction, Holding, Document, DocChunk, StrategyMetrics, RagQuery


@admin.register(User)
class CustomUserAdmin(UserAdmin):
    """
    Custom admin interface for User model
    """
    list_display = ('email', 'name', 'userid', 'role', 'balance', 'is_active', 'date_joined')
    list_filter = ('role', 'is_active', 'is_staff', 'date_joined')
    list_editable = ('role',)
    search_fields = ('email', 'name', 'userid')
    ordering = ('email',)
    
    fieldsets = (
        (None, {'fields': ('email', 'password')}),
        ('Personal info', {'fields': ('name', 'userid', 'balance', 'role')}),
        ('Permissions', {'fields': ('is_active', 'is_staff', 'is_superuser', 'groups', 'user_permissions')}),
        ('Important dates', {'fields': ('last_login', 'date_joined')}),
    )
    
    add_fieldsets = (
        (None, {
            'classes': ('wide',),
            'fields': ('email', 'name', 'password1', 'password2'),
            'description': 'Note: User ID will be auto-generated if not provided.',
        }),
    )


@admin.register(Transaction)
class TransactionAdmin(admin.ModelAdmin):
    """
    Admin interface for Transaction model
    """
    list_display = ('user', 'transaction_type', 'debit', 'credit', 'balance_after', 'date')
    list_filter = ('transaction_type', 'date', 'user')
    search_fields = ('user__name', 'user__email', 'description')
    readonly_fields = ('date', 'balance_after')
    ordering = ('-date',)
    
    fieldsets = (
        ('Transaction Details', {
            'fields': ('user', 'transaction_type', 'description')
        }),
        ('Amounts', {
            'fields': ('debit', 'credit', 'balance_after')
        }),
        ('Timing', {
            'fields': ('date',)
        }),
    )


@admin.register(Holding)
class HoldingAdmin(admin.ModelAdmin):
    """
    Admin interface for Holding model
    """
    list_display = ('user', 'stock', 'quantity', 'buying_price', 'current_price', 'profit_loss', 'profit_loss_percentage')
    list_filter = ('stock', 'date_purchased', 'user')
    search_fields = ('user__name', 'user__email', 'stock')
    readonly_fields = ('total_invested', 'current_value', 'profit_loss', 'profit_loss_percentage', 'date_purchased')
    ordering = ('-date_purchased',)
    
    fieldsets = (
        ('Holding Details', {
            'fields': ('user', 'stock', 'quantity')
        }),
        ('Pricing', {
            'fields': ('buying_price', 'current_price', 'date_purchased')
        }),
        ('Calculated Values', {
            'fields': ('total_invested', 'current_value', 'profit_loss', 'profit_loss_percentage'),
            'classes': ('collapse',)
        }),
    )



@admin.register(Document)
class DocumentAdmin(admin.ModelAdmin):
    list_display = ('symbol', 'doc_type', 'title', 'filed_date', 'created_at')
    list_filter = ('doc_type',)
    search_fields = ('symbol', 'title')


@admin.register(DocChunk)
class DocChunkAdmin(admin.ModelAdmin):
    list_display = ('document', 'chunk_index', 'section', 'token_count')
    list_filter = ('document__doc_type',)
    search_fields = ('symbol', 'content')
    exclude = ('embedding',)


@admin.register(StrategyMetrics)
class StrategyMetricsAdmin(admin.ModelAdmin):
    list_display = ('symbol', 'strategy', 'output_signal', 'confidence', 'target_price', 'created_at')
    list_filter = ('strategy',)
    search_fields = ('symbol',)


@admin.register(RagQuery)
class RagQueryAdmin(admin.ModelAdmin):
    list_display = ('symbol', 'question', 'model', 'latency_ms', 'created_at')
    search_fields = ('symbol', 'question')
