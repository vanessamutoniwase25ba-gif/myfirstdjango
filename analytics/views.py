import csv
import json

from django.core.paginator import Paginator
from django.db.models import Q
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.shortcuts import render

from .models import DataQualityAudit
from .services import (
    DashboardFilters,
    build_account_analytics,
    build_channel_breakdown,
    build_customer_analytics,
    build_kpis,
    build_loan_analytics,
    build_monthly_trends,
    build_regional_summary,
    build_segment_matrix,
    build_transaction_type_breakdown,
    filtered_querysets,
    get_assessment_content,
    get_filter_options,
)

from django.contrib import messages
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import UserCreationForm
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from functools import wraps
from django.shortcuts import redirect

def regular_user_required(view_func):
    @wraps(view_func)
    def wrapper(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect("analytics:login")

        if request.user.is_staff or request.user.is_superuser:
            messages.error(
                request,
                "Administrators must use the Admin Panel."
            )
            return redirect("analytics:login")

        return view_func(request, *args, **kwargs)

    return wrapper

def _base_context(request: HttpRequest, active_tab: str) -> tuple[dict, tuple]:
    filters = DashboardFilters.from_request(request)
    querysets = filtered_querysets(filters)
    customers, accounts, transactions, loans = querysets
    kpis = build_kpis(customers, accounts, transactions, loans)

    ctx = {
        "active_tab": active_tab,
        "filters": filters,
        "filter_options": get_filter_options(),
        "kpis": kpis,
        "query_string": request.META.get("QUERY_STRING", ""),
    }
    return ctx, querysets


@login_required
def overview_view(request: HttpRequest) -> HttpResponse:
    """Executive overview dashboard with KPIs and multi-domain charts."""
    ctx, (customers, accounts, transactions, loans) = _base_context(request, "overview")
    segment_matrix = build_segment_matrix(customers, accounts, transactions, loans)
    regional_summary = build_regional_summary(customers, accounts, transactions, loans)
    monthly_trends = build_monthly_trends(transactions)
    channel_breakdown = build_channel_breakdown(transactions)
    loan_analytics = build_loan_analytics(loans)

    chart_payload = {
        "segments": {
            "labels": [r["segment"] for r in segment_matrix],
            "customers": [r["customers"] for r in segment_matrix],
            "balances_m": [round(r["total_balance"] / 1_000_000, 2) for r in segment_matrix],
            "loans_m": [round(r["loan_outstanding"] / 1_000_000, 2) for r in segment_matrix],
            "digital_pct": [r["digital_pct"] for r in segment_matrix],
            "npl_pct": [r["npl_pct"] for r in segment_matrix],
        },
        "regions": {
            "labels": [r["region"] for r in regional_summary],
            "balances_m": [round(r["total_balance"] / 1_000_000, 2) for r in regional_summary],
            "loans_m": [round(r["loan_outstanding"] / 1_000_000, 2) for r in regional_summary],
            "customers": [r["customers"] for r in regional_summary],
        },
        "monthly": {
            "labels": [r["month"] for r in monthly_trends],
            "digital_count": [r["digital_count"] for r in monthly_trends],
            "traditional_count": [r["traditional_count"] for r in monthly_trends],
            "value_m": [round(r["value"] / 1_000_000, 2) for r in monthly_trends],
            "digital_pct": [r["digital_pct"] for r in monthly_trends],
        },
        "channels": {
            "labels": [r["channel"] for r in channel_breakdown],
            "counts": [r["count"] for r in channel_breakdown],
            "is_digital": [r["is_digital"] for r in channel_breakdown],
        },
        "loan_status": {
            "labels": [r["loan_status"] for r in loan_analytics["by_status"]],
            "outstanding_m": [
                round(r["outstanding"] / 1_000_000, 2) for r in loan_analytics["by_status"]
            ],
            "counts": [r["count"] for r in loan_analytics["by_status"]],
        },
    }

    ctx.update(
        {
            "segment_matrix": segment_matrix,
            "regional_summary": regional_summary,
            "chart_payload_json": json.dumps(chart_payload),
        }
    )
    return render(request, "analytics/overview.html", ctx)


@login_required
def customers_view(request: HttpRequest) -> HttpResponse:
    """Customer profile, demographics, tenure, branch distribution, and 5-segment comparison."""
    ctx, (customers, accounts, transactions, loans) = _base_context(request, "customers")
    segment_matrix = build_segment_matrix(customers, accounts, transactions, loans)
    cust_analytics = build_customer_analytics(customers)

    search_q = request.GET.get("q", "").strip()
    cust_list = customers.select_related("branch")
    if search_q:
        cust_list = cust_list.filter(
            Q(customer_id__icontains=search_q)
            | Q(segment__icontains=search_q)
            | Q(region__icontains=search_q)
            | Q(branch__branch_name__icontains=search_q)
        )
    page_obj = Paginator(cust_list, 15).get_page(request.GET.get("page"))

    chart_payload = {
        "age_groups": {
            "labels": [r["age_group"] for r in cust_analytics["age_rows"]],
            "counts": [r["count"] for r in cust_analytics["age_rows"]],
        },
        "gender": {
            "labels": [r["gender"] for r in cust_analytics["gender_rows"]],
            "counts": [r["count"] for r in cust_analytics["gender_rows"]],
        },
        "tenure": {
            "labels": [r["bucket"] for r in cust_analytics["tenure_rows"]],
            "counts": [r["count"] for r in cust_analytics["tenure_rows"]],
        },
        "segments": {
            "labels": [r["segment"] for r in segment_matrix],
            "avg_age": [r["avg_age"] for r in segment_matrix],
            "customers": [r["customers"] for r in segment_matrix],
        },
    }

    ctx.update(
        {
            "segment_matrix": segment_matrix,
            "cust_analytics": cust_analytics,
            "page_obj": page_obj,
            "search_q": search_q,
            "chart_payload_json": json.dumps(chart_payload),
        }
    )
    return render(request, "analytics/customers.html", ctx)


@login_required
def accounts_view(request: HttpRequest) -> HttpResponse:
    """Deposit portfolio, account types, dormancy, customer count vs value, and top 10 depositors."""
    ctx, (customers, accounts, transactions, loans) = _base_context(request, "accounts")

    acct_analytics = build_account_analytics(accounts, customers)
    segment_matrix = build_segment_matrix(customers, accounts, transactions, loans)
    regional_summary = build_regional_summary(customers, accounts, transactions, loans)

    # Search functionality
    search_q = request.GET.get("q", "").strip()

    acct_list = accounts.select_related("customer")

    if search_q:
        acct_list = acct_list.filter(
            Q(account_id__icontains=search_q)
            | Q(customer__customer_id__icontains=search_q)
            | Q(account_type__icontains=search_q)
            | Q(account_status__icontains=search_q)
            | Q(segment__icontains=search_q)
            | Q(region__icontains=search_q)
            | Q(gender__icontains=search_q)
        )

    # Pagination
    paginator = Paginator(acct_list, 15)
    page_obj = paginator.get_page(request.GET.get("page"))

    chart_payload = {
        "account_types": {
            "labels": [r["account_type"] for r in acct_analytics["by_type"]],
            "balances_m": [
                round(r["total_balance"] / 1_000_000, 2)
                for r in acct_analytics["by_type"]
            ],
            "counts": [r["count"] for r in acct_analytics["by_type"]],
        },
        "count_vs_value": {
            "labels": [r["segment"] for r in segment_matrix],
            "customer_share": [r["customer_share_pct"] for r in segment_matrix],
            "balance_share": [r["balance_share_pct"] for r in segment_matrix],
        },
        "regional_balances": {
            "labels": [r["region"] for r in regional_summary],
            "balances_m": [
                round(r["total_balance"] / 1_000_000, 2)
                for r in regional_summary
            ],
        },
    }

    ctx.update({
        "acct_analytics": acct_analytics,
        "segment_matrix": segment_matrix,
        "page_obj": page_obj,
        "search_q": search_q,
        "chart_payload_json": json.dumps(chart_payload),
    })

    return render(request, "analytics/accounts.html", ctx)


@login_required
def transactions_view(request: HttpRequest) -> HttpResponse:
    """Transaction channels, digital adoption (Mobile + Internet), types, and monthly trends."""
    ctx, (customers, accounts, transactions, loans) = _base_context(request, "transactions")
    channel_rows = build_channel_breakdown(transactions)
    type_rows = build_transaction_type_breakdown(transactions)
    monthly_rows = build_monthly_trends(transactions)
    segment_matrix = build_segment_matrix(customers, accounts, transactions, loans)

    search_q = request.GET.get("q", "").strip()
    txn_list = transactions.select_related("customer")
    if search_q:
        txn_list = txn_list.filter(
            Q(transaction_id__icontains=search_q)
            | Q(customer_id__icontains=search_q)
            | Q(channel__icontains=search_q)
            | Q(transaction_type__icontains=search_q)
        )
    page_obj = Paginator(txn_list, 15).get_page(request.GET.get("page"))

    chart_payload = {
        "monthly": {
            "labels": [r["month"] for r in monthly_rows],
            "digital_count": [r["digital_count"] for r in monthly_rows],
            "traditional_count": [r["traditional_count"] for r in monthly_rows],
            "digital_pct": [r["digital_pct"] for r in monthly_rows],
            "value_m": [round(r["value"] / 1_000_000, 2) for r in monthly_rows],
        },
        "channels": {
            "labels": [r["channel"] for r in channel_rows],
            "counts": [r["count"] for r in channel_rows],
            "values_m": [round(r["value"] / 1_000_000, 2) for r in channel_rows],
        },
        "types": {
            "labels": [r["transaction_type"] for r in type_rows],
            "values_m": [round(r["value"] / 1_000_000, 2) for r in type_rows],
            "counts": [r["count"] for r in type_rows],
        },
        "segment_digital": {
            "labels": [r["segment"] for r in segment_matrix],
            "digital_pct": [r["digital_pct"] for r in segment_matrix],
        },
    }

    ctx.update(
        {
            "channel_rows": channel_rows,
            "type_rows": type_rows,
            "monthly_rows": monthly_rows,
            "segment_matrix": segment_matrix,
            "page_obj": page_obj,
            "search_q": search_q,
            "chart_payload_json": json.dumps(chart_payload),
        }
    )
    return render(request, "analytics/transactions.html", ctx)



@login_required
def loans_view(request: HttpRequest) -> HttpResponse:
    """Loan portfolio, credit quality, NPL exposure by segment/region/type, and risk actions."""
    ctx, (customers, accounts, transactions, loans) = _base_context(request, "loans")

    loan_analytics = build_loan_analytics(loans)
    segment_matrix = build_segment_matrix(customers, accounts, transactions, loans)
    regional_summary = build_regional_summary(customers, accounts, transactions, loans)

    # Search functionality
    search_q = request.GET.get("q", "").strip()

    loan_list = loans.select_related("customer")

    if search_q:
        loan_list = loan_list.filter(
            Q(loan_id__icontains=search_q)
            | Q(customer__customer_id__icontains=search_q)
            | Q(loan_type__icontains=search_q)
            | Q(loan_status__icontains=search_q)
            | Q(segment__icontains=search_q)
            | Q(region__icontains=search_q)
            | Q(gender__icontains=search_q)
        )

    # Pagination
    paginator = Paginator(loan_list, 15)
    page_obj = paginator.get_page(request.GET.get("page"))

    chart_payload = {
        "status": {
            "labels": [r["loan_status"] for r in loan_analytics["by_status"]],
            "outstanding_m": [
                round(r["outstanding"] / 1_000_000, 2)
                for r in loan_analytics["by_status"]
            ],
            "counts": [r["count"] for r in loan_analytics["by_status"]],
        },
        "types": {
            "labels": [r["loan_type"] for r in loan_analytics["by_type"]],
            "outstanding_m": [
                round(r["outstanding"] / 1_000_000, 2)
                for r in loan_analytics["by_type"]
            ],
            "npl_pct": [r["npl_pct"] for r in loan_analytics["by_type"]],
        },
        "segment_npl": {
            "labels": [r["segment"] for r in segment_matrix],
            "outstanding_m": [
                round(r["loan_outstanding"] / 1_000_000, 2)
                for r in segment_matrix
            ],
            "npl_pct": [r["npl_pct"] for r in segment_matrix],
        },
        "regional_npl": {
            "labels": [r["region"] for r in regional_summary],
            "outstanding_m": [
                round(r["loan_outstanding"] / 1_000_000, 2)
                for r in regional_summary
            ],
            "npl_pct": [r["npl_pct"] for r in regional_summary],
        },
    }

    ctx.update({
        "loan_analytics": loan_analytics,
        "segment_matrix": segment_matrix,
        "regional_summary": regional_summary,
        "page_obj": page_obj,
        "search_q": search_q,
        "chart_payload_json": json.dumps(chart_payload),
    })

    return render(request, "analytics/loans.html", ctx)



@login_required
def insights_view(request: HttpRequest) -> HttpResponse:
    """Business understanding, data-quality audit, recommendations, and Q&A guide."""
    ctx, (customers, accounts, transactions, loans) = _base_context(request, "insights")
    audits = DataQualityAudit.objects.all()
    assessment = get_assessment_content()
    segment_matrix = build_segment_matrix(customers, accounts, transactions, loans)

    ctx.update(
        {
            "audits": audits,
            "assessment": assessment,
            "segment_matrix": segment_matrix,
        }
    )
    return render(request, "analytics/insights.html", ctx)


@login_required
def export_segment_summary_csv(request: HttpRequest) -> HttpResponse:
    """Export the currently filtered 5-segment summary table as a CSV download."""
    filters = DashboardFilters.from_request(request)
    customers, accounts, transactions, loans = filtered_querysets(filters)
    matrix = build_segment_matrix(customers, accounts, transactions, loans)

    response = HttpResponse(content_type="text/csv")
    response["Content-Disposition"] = 'attachment; filename="banking_segment_summary.csv"'
    writer = csv.writer(response)
    writer.writerow(
        [
            "Segment",
            "Customers",
            "Customer_Share_%",
            "Avg_Age",
            "Avg_Tenure_Years",
            "Total_Balance_RWF",
            "Balance_Share_%",
            "Avg_Balance_per_Customer_RWF",
            "Transactions",
            "Txn_Value_RWF",
            "Digital_Adoption_%",
            "Borrowers",
            "Loan_Outstanding_RWF",
            "NPL_%",
        ]
    )
    for row in matrix:
        writer.writerow(
            [
                row["segment"],
                row["customers"],
                row["customer_share_pct"],
                row["avg_age"],
                row["avg_tenure"],
                round(row["total_balance"], 2),
                row["balance_share_pct"],
                round(row["avg_balance_per_customer"], 2),
                row["transactions"],
                round(row["txn_value"], 2),
                row["digital_pct"],
                row["borrowers"],
                round(row["loan_outstanding"], 2),
                row["npl_pct"],
            ]
        )
    return response


@login_required
def api_summary(request: HttpRequest) -> JsonResponse:
    """JSON API returning filtered KPIs and segment summary."""
    filters = DashboardFilters.from_request(request)
    customers, accounts, transactions, loans = filtered_querysets(filters)
    return JsonResponse(
        {
            "filters": filters.as_dict(),
            "kpis": build_kpis(customers, accounts, transactions, loans),
            "segments": build_segment_matrix(customers, accounts, transactions, loans),
        }
    )



def login_view(request: HttpRequest) -> HttpResponse:
    """Authenticate regular users only."""

    # Check whether someone is already logged in
    if request.user.is_authenticated:

        # Prevent administrators from accessing the user portal
        if request.user.is_staff or request.user.is_superuser:
            messages.error(
                request,
                "You are logged in as an administrator. "
                "Please use the Admin Panel."
            )
            return render(request, "analytics/login.html")

        # Regular users go directly to their dashboard
        return redirect("analytics:overview")

    # Process login form submission
    if request.method == "POST":

        username = request.POST.get("username", "").strip()
        password = request.POST.get("password", "")

        # Authenticate user credentials
        user = authenticate(
            request,
            username=username,
            password=password
        )

        if user is not None:

            # Check whether the account is active
            if not user.is_active:
                messages.error(
                    request,
                    "This account is inactive. Please contact an admin."
                )

            # Block administrators from using the normal login
            elif user.is_staff or user.is_superuser:
                messages.error(
                    request,
                    "Administrators must use the Admin Panel."
                )

            # Allow regular users to log in
            else:
                login(request, user)
                messages.success(
                    request,
                    f"Welcome back, {user.username}!"
                )
                return redirect("analytics:overview")

        else:
            messages.error(
                request,
                "Invalid username or password. "
                "Please check your details and try again."
            )

    # Display the login page
    return render(
        request,
        "analytics/login.html",
        {"next": request.GET.get("next", "")}
    )


def signup_view(request: HttpRequest) -> HttpResponse:
    """Register a new user account in the database and log them in."""
    if request.user.is_authenticated:
        return redirect("analytics:overview")

    if request.method == "POST":
        form = UserCreationForm(request.POST)
        if form.is_valid():
            user = form.save()
            login(request, user)
            messages.success(request, f"Account created! Welcome, {user.username}.")
            return redirect("analytics:overview")
        messages.error(request, "Please fix the errors below to create your account.")
    else:
        form = UserCreationForm()

    return render(request, "analytics/signup.html", {"form": form})


@require_POST
def logout_view(request: HttpRequest) -> HttpResponse:
    """Sign out the current user."""
    logout(request)
    messages.info(request, "You have been logged out.")
    return redirect("analytics:login")
