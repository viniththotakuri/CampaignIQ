"""
Flasgger / Swagger OpenAPI Specifications for CampaignIQ
PS-8 Banking Call Center Intelligence System

Documents all existing Flask REST API endpoints across 10 operational categories
with interactive Try-It-Out support at /apidocs/.
"""

SWAGGER_CONFIG = {
    "headers": [],
    "specs": [
        {
            "endpoint": "apispec_1",
            "route": "/apispec_1.json",
            "rule_filter": lambda rule: rule.rule.startswith("/api"),
            "model_filter": lambda tag: True,
        }
    ],
    "static_url_path": "/flasgger_static",
    "swagger_ui": True,
    "specs_route": "/apidocs/",
    "uiversion": 3,
}

SWAGGER_TEMPLATE = {
    "swagger": "2.0",
    "info": {
        "title": "CampaignIQ — Banking Call Center Intelligence API",
        "description": (
            "Interactive REST API documentation for CampaignIQ (Flask + SQLite/SQLAlchemy + XGBoost ML). "
            "Supports live Try-It-Out execution against the relational database and pre-trained XGBoost models."
        ),
        "version": "2.1.0",
    },
    "basePath": "/",
    "schemes": ["http", "https"],
    "tags": [
        {"name": "Dashboard APIs", "description": "System metadata, database connectivity, and ML model readiness diagnostics."},
        {"name": "Customer Management APIs", "description": "Customer CRUD, search/filtering, validation, duplicate checks, and CSV bulk import."},
        {"name": "Campaign Management APIs", "description": "Campaign creation, editing, lifecycle transitions, and batch scoring launches."},
        {"name": "Machine Learning / Prediction APIs", "description": "Real-time XGBoost and Missingness-Aware V2 inference endpoints."},
        {"name": "Customer Prioritization APIs", "description": "Ranked High/Medium/Low customer calling queues by subscription propensity."},
        {"name": "Agent Management APIs", "description": "Team authentication, calling agent capacity/status, personalized queues, and Smart Next Call."},
        {"name": "Workload Assignment APIs", "description": "Balanced workload preview, distribution, listing, and manual reassignment."},
        {"name": "Call Logs APIs", "description": "Telemarketing call outcome disposition logging and call history retrieval."},
        {"name": "Follow-up Management APIs", "description": "Scheduled callback tracking, overdue detection, and follow-up resolution."},
        {"name": "Reports and Analytics APIs", "description": "Database-driven Team Leader, Calling Agent, and Campaign Performance analytics."},
    ],
}


def _err_example(message, errors=None):
    payload = {"status": "error", "message": message}
    if errors:
        payload["errors"] = errors
    return {"application/json": payload}


SWAGGER_SPECS = {
    # ------------------------------------------------------------------
    # 1. DASHBOARD APIs
    # ------------------------------------------------------------------
    "api_info": {
        "tags": ["Dashboard APIs"],
        "summary": "Get system metadata and API status",
        "description": "Returns CampaignIQ application metadata, version, stakeholder info, and running status.",
        "produces": ["application/json"],
        "responses": {
            "200": {
                "description": "System operational metadata",
                "examples": {
                    "application/json": {
                        "system": "CampaignIQ — Banking Call Center Intelligence System",
                        "version": "1.0.0",
                        "stakeholder": "Banking Call Center Team (Team Leader & Calling Agents)",
                        "framework": "Flask with SQLAlchemy & XGBoost Intelligence Engine",
                        "status": "running",
                    }
                },
            }
        },
    },
    "health_check": {
        "tags": ["Dashboard APIs"],
        "summary": "System health & ML readiness diagnostics",
        "description": "Verifies SQLite/SQLAlchemy table connectivity, record counts, and both XGBoost models + preprocessors.",
        "produces": ["application/json"],
        "responses": {
            "200": {
                "description": "Database and ML intelligence engine are healthy",
                "examples": {
                    "application/json": {
                        "status": "healthy",
                        "database": {
                            "connected": True,
                            "engine": "sqlite:///backend/campaigniq.db",
                            "table_counts": {
                                "users": 4,
                                "customers": 27,
                                "campaigns": 18,
                                "predictions": 402,
                                "assignments": 177,
                                "call_logs": 29,
                                "followups": 9,
                            },
                        },
                        "ml_intelligence": {
                            "ready": True,
                            "original_xgboost_loaded": True,
                            "original_preprocessor_loaded": True,
                            "v2_xgboost_loaded": True,
                            "v2_preprocessor_loaded": True,
                        },
                    }
                },
            },
            "503": {
                "description": "Database disconnected or ML model artifact missing",
                "examples": {"application/json": {"status": "degraded"}},
            },
        },
    },

    # ------------------------------------------------------------------
    # 2. CUSTOMER MANAGEMENT APIs
    # ------------------------------------------------------------------
    "api_list_customers": {
        "tags": ["Customer Management APIs"],
        "summary": "List and filter customers",
        "description": "Returns a paginated customer list with search, demographic filters, campaign filter, and operational status.",
        "produces": ["application/json"],
        "parameters": [
            {"name": "page", "in": "query", "type": "integer", "default": 1, "description": "Page number (>= 1)"},
            {"name": "page_size", "in": "query", "type": "integer", "default": 25, "description": "Items per page (1-100)"},
            {"name": "search", "in": "query", "type": "string", "description": "Search by ID, name, phone, or job"},
            {"name": "campaign_id", "in": "query", "type": "integer", "description": "Filter by campaign ID"},
            {"name": "job", "in": "query", "type": "string", "description": "Filter by job category (e.g. admin., management)"},
            {"name": "education", "in": "query", "type": "string", "description": "Filter by education level"},
            {"name": "marital", "in": "query", "type": "string", "description": "Filter by marital status"},
            {"name": "housing", "in": "query", "type": "string", "enum": ["yes", "no", "unknown"], "description": "Filter by housing loan"},
            {"name": "loan", "in": "query", "type": "string", "enum": ["yes", "no", "unknown"], "description": "Filter by personal loan"},
            {"name": "poutcome", "in": "query", "type": "string", "enum": ["nonexistent", "failure", "success"], "description": "Previous campaign outcome"},
            {"name": "status", "in": "query", "type": "string", "description": "Filter by operational status (New, Prioritized, Assigned, Subscribed, etc.)"},
            {"name": "sort", "in": "query", "type": "string", "enum": ["id_asc", "newest"], "default": "id_asc", "description": "Sort order"},
        ],
        "responses": {
            "200": {
                "description": "Paginated customer records",
                "examples": {
                    "application/json": {
                        "status": "success",
                        "page": 1,
                        "page_size": 25,
                        "total_pool": 27,
                        "total_count": 27,
                        "total_pages": 2,
                        "count": 25,
                        "customers": [
                            {
                                "id": 1,
                                "name": "Aarav Patel",
                                "phone": "+91 98201 11201",
                                "age": 56,
                                "job": "housemaid",
                                "customer_status": "Subscribed",
                                "latest_priority": "Medium",
                                "latest_probability": 31.2,
                                "campaign_id": 1,
                                "campaign_name": "Q4 Bank Term Deposit Drive",
                            }
                        ],
                    }
                },
            }
        },
    },
    "api_create_customer": {
        "tags": ["Customer Management APIs"],
        "summary": "Create a new customer (auto-scores and assigns when campaign_id is provided)",
        "description": (
            "Validates and stores a new customer record. When an active campaign_id is provided, "
            "automatically runs XGBoost prediction, classifies High/Medium/Low priority, saves the prediction, "
            "and assigns an active calling agent via workload balancing."
        ),
        "consumes": ["application/json"],
        "produces": ["application/json"],
        "parameters": [
            {
                "name": "body",
                "in": "body",
                "required": True,
                "schema": {
                    "type": "object",
                    "required": ["name", "phone", "age", "job", "marital", "education", "default", "housing", "loan"],
                    "properties": {
                        "campaign_id": {"type": "integer", "example": 1, "description": "Active campaign ID for automatic ML scoring and agent assignment"},
                        "name": {"type": "string", "example": "Ananya Desai"},
                        "phone": {"type": "string", "example": "+91 98201 55443"},
                        "age": {"type": "integer", "example": 34},
                        "job": {"type": "string", "example": "management"},
                        "marital": {"type": "string", "example": "married"},
                        "education": {"type": "string", "example": "university.degree"},
                        "default": {"type": "string", "example": "no"},
                        "housing": {"type": "string", "example": "yes"},
                        "loan": {"type": "string", "example": "no"},
                        "contact": {"type": "string", "example": "cellular"},
                        "month": {"type": "string", "example": "aug"},
                        "day_of_week": {"type": "string", "example": "wed"},
                        "campaign": {"type": "integer", "example": 1},
                        "pdays": {"type": "integer", "example": 5},
                        "previous": {"type": "integer", "example": 2},
                        "poutcome": {"type": "string", "example": "success"},
                        "emp_var_rate": {"type": "number", "example": -1.7},
                        "cons_price_idx": {"type": "number", "example": 94.027},
                        "cons_conf_idx": {"type": "number", "example": -38.3},
                        "euribor3m": {"type": "number", "example": 0.899},
                        "nr_employed": {"type": "number", "example": 4991.6},
                    },
                },
            }
        ],
        "responses": {
            "201": {
                "description": "Customer created (and automatically scored & assigned if campaign_id provided)",
                "examples": {
                    "application/json": {
                        "status": "success",
                        "message": "Customer 'Ananya Desai' added & scored: 84.12% (High Priority) — Assigned to Rahul Sharma.",
                        "customer": {"id": 28, "name": "Ananya Desai", "phone": "+91 98201 55443", "campaign_id": 1},
                        "prediction": {"subscription_probability": 0.8412, "subscription_percentage": 84.12, "priority": "High"},
                        "assignment": {"id": 178, "campaign_id": 1, "customer_id": 28, "agent_id": 2, "agent_name": "Rahul Sharma"},
                    }
                },
            },
            "400": {
                "description": "Validation error or inactive/missing campaign",
                "examples": _err_example("Customer validation failed. Please check highlighted fields.", {"age": "age must be between 17 and 100."}),
            },
            "409": {
                "description": "Duplicate phone number",
                "examples": _err_example("Duplicate customer detected: phone +91 98201 55443 is already registered.", {"phone": "Phone number already exists."}),
            },
            "500": {"description": "Server error", "examples": _err_example("Failed to create customer.")},
        },
    },
    "api_get_customer": {
        "tags": ["Customer Management APIs"],
        "summary": "Get full customer details",
        "description": "Returns customer demographics, ML prediction history, assignments, recent call logs, and follow-ups.",
        "produces": ["application/json"],
        "parameters": [
            {"name": "customer_id", "in": "path", "type": "integer", "required": True, "description": "Customer ID"}
        ],
        "responses": {
            "200": {
                "description": "Customer profile with operational history",
                "examples": {
                    "application/json": {
                        "status": "success",
                        "customer": {
                            "id": 1,
                            "name": "Aarav Patel",
                            "phone": "+91 98201 11201",
                            "predictions": [],
                            "assignments": [],
                            "recent_calls": [],
                            "followups": [],
                        },
                    }
                },
            },
            "404": {"description": "Customer not found", "examples": _err_example("Customer not found.")},
        },
    },
    "api_update_customer": {
        "tags": ["Customer Management APIs"],
        "summary": "Update an existing customer",
        "description": "Validates and updates partial or full customer fields with duplicate phone protection.",
        "consumes": ["application/json"],
        "produces": ["application/json"],
        "parameters": [
            {"name": "customer_id", "in": "path", "type": "integer", "required": True, "description": "Customer ID"},
            {
                "name": "body",
                "in": "body",
                "required": True,
                "schema": {
                    "type": "object",
                    "properties": {
                        "name": {"type": "string", "example": "Aarav Patel"},
                        "phone": {"type": "string", "example": "+91 98201 11201"},
                        "age": {"type": "integer", "example": 57},
                        "job": {"type": "string", "example": "retired"},
                        "housing": {"type": "string", "example": "no"},
                    },
                },
            },
        ],
        "responses": {
            "200": {"description": "Customer updated successfully", "examples": {"application/json": {"status": "success", "message": "Customer 'Aarav Patel' updated successfully."}}},
            "400": {"description": "Validation failed", "examples": _err_example("Customer validation failed.")},
            "404": {"description": "Customer not found", "examples": _err_example("Customer not found.")},
            "409": {"description": "Duplicate phone number", "examples": _err_example("Duplicate phone number.")},
            "500": {"description": "Server error", "examples": _err_example("Failed to update customer.")},
        },
    },
    "api_delete_customer": {
        "tags": ["Customer Management APIs"],
        "summary": "Delete a customer record",
        "description": "Deletes a customer if no historical call logs or follow-ups exist (audit preservation).",
        "produces": ["application/json"],
        "parameters": [
            {"name": "customer_id", "in": "path", "type": "integer", "required": True, "description": "Customer ID"}
        ],
        "responses": {
            "200": {"description": "Customer deleted", "examples": {"application/json": {"status": "success", "message": "Customer deleted successfully."}}},
            "404": {"description": "Customer not found", "examples": _err_example("Customer not found.")},
            "409": {"description": "Customer protected due to existing call logs or follow-ups", "examples": _err_example("Cannot delete customer with existing call logs or scheduled follow-ups. Historical records are preserved.")},
            "500": {"description": "Server error", "examples": _err_example("Failed to delete customer.")},
        },
    },
    "api_download_customer_template": {
        "tags": ["Customer Management APIs"],
        "summary": "Download CSV import template",
        "description": "Downloads a pre-formatted CSV template matching the SQLite customer and XGBoost ML schema.",
        "produces": ["text/csv"],
        "responses": {
            "200": {"description": "CSV template file attachment (campaigniq_customer_template.csv)"}
        },
    },
    "api_import_customers_csv": {
        "tags": ["Customer Management APIs"],
        "summary": "Bulk import customers from CSV",
        "description": (
            "Uploads a .csv file (up to 2,000 rows, 5 MB). Validates schema, detects DB and intra-CSV duplicates, "
            "imports valid rows in chunks, and when campaign_id is provided, runs batch ML predictions and balanced agent assignment."
        ),
        "consumes": ["multipart/form-data"],
        "produces": ["application/json"],
        "parameters": [
            {"name": "file", "in": "formData", "type": "file", "required": True, "description": "CSV file to import"},
            {"name": "campaign_id", "in": "formData", "type": "integer", "required": False, "description": "Active campaign ID for automatic batch prediction & assignment"},
        ],
        "responses": {
            "200": {
                "description": "CSV import, prediction, and assignment summary report",
                "examples": {
                    "application/json": {
                        "status": "success",
                        "message": "CSV processed: 4 imported, 1 duplicates skipped, 1 invalid, 4 predicted, 4 assigned.",
                        "import_report": {
                            "import_id": "550e8400-e29b-41d4-a716-446655440000",
                            "total_rows": 6,
                            "imported_count": 4,
                            "duplicates_skipped": 1,
                            "invalid_rows_count": 1,
                            "predicted_count": 4,
                            "failed_predictions": 0,
                        },
                    }
                },
            },
            "400": {"description": "Invalid file, missing columns, or inactive campaign", "examples": _err_example("Missing required CSV column(s): age.")},
            "500": {"description": "Import transaction failed", "examples": _err_example("Unexpected CSV import error.")},
        },
    },
    "api_get_import_report": {
        "tags": ["Customer Management APIs"],
        "summary": "Get CSV import summary report",
        "description": "Retrieves the summary report and rejected rows list for a completed CSV import ID.",
        "produces": ["application/json"],
        "parameters": [
            {"name": "import_id", "in": "path", "type": "string", "required": True, "description": "Import UUID"}
        ],
        "responses": {
            "200": {"description": "Import report found", "examples": {"application/json": {"status": "success", "import_report": {"import_id": "550e8400", "total_rows": 6, "imported_count": 4}}}},
            "404": {"description": "Import report not found", "examples": _err_example("Import report not found.")},
        },
    },
    "api_download_rejected_csv": {
        "tags": ["Customer Management APIs"],
        "summary": "Download rejected CSV rows report",
        "description": "Downloads rejected and duplicate rows with error reasons as a CSV file.",
        "produces": ["text/csv"],
        "parameters": [
            {"name": "import_id", "in": "path", "type": "string", "required": True, "description": "Import UUID"}
        ],
        "responses": {
            "200": {"description": "Rejected rows CSV file"},
            "404": {"description": "Import report not found", "examples": _err_example("Import report not found.")},
        },
    },

    # ------------------------------------------------------------------
    # 3. CAMPAIGN MANAGEMENT APIs
    # ------------------------------------------------------------------
    "list_campaigns": {
        "tags": ["Campaign Management APIs"],
        "summary": "List all campaigns with live performance",
        "description": "Returns all campaigns (optionally filtered by status) along with customer, prediction, priority, and conversion metrics.",
        "produces": ["application/json"],
        "parameters": [
            {"name": "status", "in": "query", "type": "string", "enum": ["created", "draft", "active", "paused", "completed"], "description": "Filter by lifecycle status"}
        ],
        "responses": {
            "200": {
                "description": "List of campaigns",
                "examples": {
                    "application/json": {
                        "status": "success",
                        "campaigns": [
                            {
                                "id": 1,
                                "name": "Q4 Bank Term Deposit Drive",
                                "product": "Term Deposit",
                                "status": "active",
                                "total_customers": 27,
                                "predicted_customers": 27,
                                "completed_calls": 23,
                                "successful_subscriptions": 11,
                                "conversion_rate": 47.83,
                            }
                        ],
                    }
                },
            }
        },
    },
    "api_create_campaign": {
        "tags": ["Campaign Management APIs"],
        "summary": "Create a new campaign",
        "description": "Creates a banking marketing campaign in 'created' or 'active' status.",
        "consumes": ["application/json"],
        "produces": ["application/json"],
        "parameters": [
            {
                "name": "body",
                "in": "body",
                "required": True,
                "schema": {
                    "type": "object",
                    "required": ["name"],
                    "properties": {
                        "name": {"type": "string", "example": "December Term Deposit Campaign"},
                        "product": {"type": "string", "example": "Term Deposit"},
                        "description": {"type": "string", "example": "Promote term deposits to eligible banking customers."},
                        "start_date": {"type": "string", "example": "2026-12-01"},
                        "end_date": {"type": "string", "example": "2026-12-31"},
                        "target_calls": {"type": "integer", "example": 100},
                        "status": {"type": "string", "enum": ["created", "draft", "active"], "example": "active"},
                        "created_by": {"type": "integer", "example": 1},
                    },
                },
            }
        ],
        "responses": {
            "201": {
                "description": "Campaign created successfully",
                "examples": {
                    "application/json": {
                        "status": "success",
                        "message": "Campaign 'December Term Deposit Campaign' created (ACTIVE).",
                        "campaign": {"id": 19, "name": "December Term Deposit Campaign", "product": "Term Deposit", "status": "active"},
                    }
                },
            },
            "400": {"description": "Invalid campaign details or dates", "examples": _err_example("Campaign name is required.")},
            "500": {"description": "Server error", "examples": _err_example("Failed to create campaign.")},
        },
    },
    "get_campaign_detail": {
        "tags": ["Campaign Management APIs"],
        "summary": "Get single campaign details",
        "description": "Returns campaign metadata and live performance counters from the database.",
        "produces": ["application/json"],
        "parameters": [
            {"name": "campaign_id", "in": "path", "type": "integer", "required": True, "description": "Campaign ID"}
        ],
        "responses": {
            "200": {"description": "Campaign details", "examples": {"application/json": {"status": "success", "campaign": {"id": 1, "name": "Q4 Bank Term Deposit Drive", "status": "active"}}}},
            "404": {"description": "Campaign not found", "examples": _err_example("Campaign not found")},
        },
    },
    "api_update_campaign": {
        "tags": ["Campaign Management APIs"],
        "summary": "Edit campaign details",
        "description": "Updates name, product, description, target_calls, start_date, or end_date of an existing campaign.",
        "consumes": ["application/json"],
        "produces": ["application/json"],
        "parameters": [
            {"name": "campaign_id", "in": "path", "type": "integer", "required": True, "description": "Campaign ID"},
            {
                "name": "body",
                "in": "body",
                "required": True,
                "schema": {
                    "type": "object",
                    "properties": {
                        "name": {"type": "string", "example": "December Term Deposit Campaign"},
                        "product": {"type": "string", "example": "Term Deposit"},
                        "description": {"type": "string", "example": "Updated campaign objective"},
                        "target_calls": {"type": "integer", "example": 150},
                        "start_date": {"type": "string", "example": "2026-12-01"},
                        "end_date": {"type": "string", "example": "2026-12-31"},
                    },
                },
            },
        ],
        "responses": {
            "200": {"description": "Campaign updated", "examples": {"application/json": {"status": "success", "message": "Campaign updated successfully."}}},
            "400": {"description": "Validation or campaign lookup error", "examples": _err_example("End date cannot be earlier than start date.")},
            "500": {"description": "Server error", "examples": _err_example("Failed to update campaign.")},
        },
    },
    "api_change_campaign_status": {
        "tags": ["Campaign Management APIs"],
        "summary": "Transition campaign lifecycle status",
        "description": "Transitions a campaign along Created/Draft -> Active -> Paused/Completed.",
        "consumes": ["application/json"],
        "produces": ["application/json"],
        "parameters": [
            {"name": "campaign_id", "in": "path", "type": "integer", "required": True, "description": "Campaign ID"},
            {
                "name": "body",
                "in": "body",
                "required": True,
                "schema": {
                    "type": "object",
                    "required": ["status"],
                    "properties": {
                        "status": {"type": "string", "enum": ["active", "paused", "completed"], "example": "paused"}
                    },
                },
            },
        ],
        "responses": {
            "200": {"description": "Campaign status transitioned", "examples": {"application/json": {"status": "success", "message": "Campaign is now PAUSED."}}},
            "400": {"description": "Invalid lifecycle transition or missing campaign", "examples": _err_example("Cannot change campaign status from 'completed' to 'active'.")},
            "500": {"description": "Server error", "examples": _err_example("Failed to update campaign status.")},
        },
    },
    "api_launch_campaign": {
        "tags": ["Campaign Management APIs"],
        "summary": "Launch campaign with batch ML prioritization",
        "description": "Runs batch XGBoost scoring across eligible customers, persists High/Medium/Low predictions, and activates the campaign.",
        "consumes": ["application/json"],
        "produces": ["application/json"],
        "parameters": [
            {"name": "campaign_id", "in": "path", "type": "integer", "required": True, "description": "Campaign ID"},
            {
                "name": "body",
                "in": "body",
                "required": False,
                "schema": {
                    "type": "object",
                    "properties": {"customer_limit": {"type": "integer", "example": 25}},
                },
            },
        ],
        "responses": {
            "200": {"description": "Campaign launched and scored", "examples": {"application/json": {"status": "success", "message": "Campaign launched and customers prioritized successfully."}}},
            "400": {"description": "Campaign not found or no eligible customers", "examples": _err_example("Campaign not found.")},
            "500": {"description": "Launch failed", "examples": _err_example("Launch failed.")},
        },
    },

    # ------------------------------------------------------------------
    # 4. MACHINE LEARNING / PREDICTION APIs
    # ------------------------------------------------------------------
    "api_predict_single": {
        "tags": ["Machine Learning / Prediction APIs"],
        "summary": "Predict subscription probability for a single customer",
        "description": (
            "Routes the customer input automatically to Original XGBoost (<= 3 missing optional fields) "
            "or Missingness-Aware V2 (> 3 missing optional fields) and classifies High (>= 60%), Medium (>= 30%), or Low (< 30%)."
        ),
        "consumes": ["application/json"],
        "produces": ["application/json"],
        "parameters": [
            {
                "name": "body",
                "in": "body",
                "required": True,
                "schema": {
                    "type": "object",
                    "required": ["age", "job", "marital", "education", "default", "housing", "loan"],
                    "properties": {
                        "age": {"type": "integer", "example": 25},
                        "job": {"type": "string", "example": "student"},
                        "marital": {"type": "string", "example": "single"},
                        "education": {"type": "string", "example": "university.degree"},
                        "default": {"type": "string", "example": "no"},
                        "housing": {"type": "string", "example": "no"},
                        "loan": {"type": "string", "example": "no"},
                        "contact": {"type": "string", "example": "cellular"},
                        "month": {"type": "string", "example": "aug"},
                        "day_of_week": {"type": "string", "example": "wed"},
                        "campaign": {"type": "integer", "example": 1},
                        "pdays": {"type": "integer", "example": 6},
                        "previous": {"type": "integer", "example": 2},
                        "poutcome": {"type": "string", "example": "success"},
                        "emp_var_rate": {"type": "number", "example": -1.7},
                        "cons_price_idx": {"type": "number", "example": 94.027},
                        "cons_conf_idx": {"type": "number", "example": -38.3},
                        "euribor3m": {"type": "number", "example": 0.899},
                        "nr_employed": {"type": "number", "example": 4991.6},
                    },
                },
            }
        ],
        "responses": {
            "200": {
                "description": "Prediction result",
                "examples": {
                    "application/json": {
                        "status": "success",
                        "prediction": {
                            "selected_model": "Original XGBoost",
                            "scenario": "Complete",
                            "missing_features_count": 0,
                            "subscription_probability": 0.9312,
                            "subscription_percentage": 93.12,
                            "predicted_outcome": 1,
                            "priority": "High",
                            "validation_threshold": 0.73046,
                        },
                    }
                },
            },
            "400": {"description": "Invalid customer features", "examples": _err_example("Unable to process customer input.")},
        },
    },
    "api_score_and_assign_unassigned": {
        "tags": ["Machine Learning / Prediction APIs"],
        "summary": "Score unassigned customers via ML and assign to agents",
        "description": "Finds unassigned customers, passes unpredicted ones through XGBoost to compute probability and priority, saves Predictions, and assigns active agents.",
        "consumes": ["application/json"],
        "produces": ["application/json"],
        "parameters": [
            {
                "name": "body",
                "in": "body",
                "required": False,
                "schema": {
                    "type": "object",
                    "properties": {"campaign_id": {"type": "integer", "example": 1}},
                },
            }
        ],
        "responses": {
            "200": {
                "description": "Unassigned customers scored and assigned",
                "examples": {
                    "application/json": {
                        "status": "success",
                        "message": "Processed 2 unassigned customer(s) in 'Q4 Bank Term Deposit Drive': 2 scored by ML, 2 assigned to agents.",
                        "data": {"campaign_id": 1, "customers_found": 2, "predictions_created": 2, "total_assignments_created": 2},
                    }
                },
            },
            "400": {"description": "Invalid or inactive campaign", "examples": _err_example("No active campaign found.")},
            "500": {"description": "Server error", "examples": _err_example("Failed to score and assign unassigned customers.")},
        },
    },

    # ------------------------------------------------------------------
    # 5. CUSTOMER PRIORITIZATION APIs
    # ------------------------------------------------------------------
    "api_campaign_prioritized_customers": {
        "tags": ["Customer Prioritization APIs"],
        "summary": "Get prioritized calling queue for a campaign",
        "description": "Returns customers ranked by ML subscription probability descending, including priority tier and assigned agent.",
        "produces": ["application/json"],
        "parameters": [
            {"name": "campaign_id", "in": "path", "type": "integer", "required": True, "description": "Campaign ID"},
            {"name": "priority", "in": "query", "type": "string", "enum": ["High", "Medium", "Low"], "description": "Filter by priority tier"},
            {"name": "limit", "in": "query", "type": "integer", "description": "Max records when not paginating"},
            {"name": "page", "in": "query", "type": "integer", "description": "Page number (enables pagination metadata)"},
            {"name": "page_size", "in": "query", "type": "integer", "description": "Items per page"},
        ],
        "responses": {
            "200": {
                "description": "Prioritized customer list",
                "examples": {
                    "application/json": {
                        "status": "success",
                        "campaign_id": 1,
                        "total_count": 27,
                        "page": 1,
                        "page_size": 10,
                        "total_pages": 3,
                        "count": 10,
                        "customers": [
                            {
                                "rank": 1,
                                "customer_id": 21,
                                "customer_name": "Neha Agarwal",
                                "subscription_probability": 0.9312,
                                "subscription_percentage": 93.12,
                                "priority": "High",
                                "model_used": "Original XGBoost",
                                "assigned_agent_name": "Rahul Sharma",
                            }
                        ],
                    }
                },
            }
        },
    },

    # ------------------------------------------------------------------
    # 6. AGENT MANAGEMENT APIs
    # ------------------------------------------------------------------
    "login": {
        "tags": ["Agent Management APIs"],
        "summary": "Authenticate user session",
        "description": "Validates username and password for Team Leader or Calling Agent accounts.",
        "consumes": ["application/json"],
        "produces": ["application/json"],
        "parameters": [
            {
                "name": "body",
                "in": "body",
                "required": True,
                "schema": {
                    "type": "object",
                    "required": ["username", "password"],
                    "properties": {
                        "username": {"type": "string", "example": "leader"},
                        "password": {"type": "string", "example": "leader123"},
                    },
                },
            }
        ],
        "responses": {
            "200": {"description": "Authenticated", "examples": {"application/json": {"status": "success", "message": "Welcome back, Vikram Malhotra!", "user": {"id": 1, "username": "leader", "role": "leader"}}}},
            "400": {"description": "Missing credentials", "examples": _err_example("Username and password are required.")},
            "401": {"description": "Invalid credentials", "examples": _err_example("Invalid username or password.")},
            "403": {"description": "Deactivated account", "examples": _err_example("User account is deactivated.")},
        },
    },
    "current_user": {
        "tags": ["Agent Management APIs"],
        "summary": "Get active authenticated user profile",
        "description": "Returns the currently logged-in user from session or optional ?user_id= query parameter.",
        "produces": ["application/json"],
        "parameters": [
            {"name": "user_id", "in": "query", "type": "integer", "description": "Optional user ID fallback for API clients"}
        ],
        "responses": {
            "200": {"description": "Authenticated user object", "examples": {"application/json": {"status": "success", "user": {"id": 1, "username": "leader", "full_name": "Vikram Malhotra", "role": "leader"}}}},
            "401": {"description": "Not authenticated", "examples": _err_example("Not authenticated.")},
            "404": {"description": "User not found", "examples": _err_example("User not found.")},
        },
    },
    "logout": {
        "tags": ["Agent Management APIs"],
        "summary": "Log out current session",
        "description": "Clears the Flask session cookie.",
        "produces": ["application/json"],
        "responses": {
            "200": {"description": "Logged out", "examples": {"application/json": {"status": "success", "message": "Logged out successfully."}}}
        },
    },
    "list_agents": {
        "tags": ["Agent Management APIs"],
        "summary": "List calling agents with workload & capacity",
        "description": "Lists all calling agents with active workload, capacity, pending queue, calls completed, subscriptions, and conversion rate.",
        "produces": ["application/json"],
        "responses": {
            "200": {
                "description": "Calling agents list",
                "examples": {
                    "application/json": {
                        "status": "success",
                        "agents": [
                            {
                                "id": 2,
                                "username": "agent1",
                                "full_name": "Rahul Sharma",
                                "is_active": True,
                                "active_workload": 30,
                                "max_capacity": 50,
                                "available_capacity": 20,
                                "calls_completed": 15,
                                "subscriptions": 8,
                                "conversion_rate": 53.33,
                            }
                        ],
                    }
                },
            }
        },
    },
    "update_agent_settings": {
        "tags": ["Agent Management APIs"],
        "summary": "Update agent active status or capacity",
        "description": "Allows the Team Leader to activate/deactivate an agent or adjust their max_capacity.",
        "consumes": ["application/json"],
        "produces": ["application/json"],
        "parameters": [
            {"name": "agent_id", "in": "path", "type": "integer", "required": True, "description": "Agent User ID"},
            {
                "name": "body",
                "in": "body",
                "required": True,
                "schema": {
                    "type": "object",
                    "properties": {
                        "is_active": {"type": "boolean", "example": True},
                        "max_capacity": {"type": "integer", "example": 50},
                    },
                },
            },
        ],
        "responses": {
            "200": {"description": "Agent updated", "examples": {"application/json": {"status": "success", "message": "Agent 'Rahul Sharma' updated."}}},
            "400": {"description": "Invalid capacity", "examples": _err_example("max_capacity must be between 1 and 1000.")},
            "404": {"description": "Agent not found", "examples": _err_example("Agent not found.")},
        },
    },
    "agent_calling_queue": {
        "tags": ["Agent Management APIs"],
        "summary": "Get agent's prioritized calling queue",
        "description": "Returns the calling queue for an agent ordered by High priority first, with campaign name, ML probability, call status, previous call history, and follow-up details.",
        "produces": ["application/json"],
        "parameters": [
            {"name": "agent_id", "in": "query", "type": "integer", "required": False, "description": "Agent ID (defaults to session user_id)"},
            {"name": "status", "in": "query", "type": "string", "enum": ["pending", "in_progress", "completed", "all"], "default": "pending", "description": "Assignment status filter"},
            {"name": "campaign_id", "in": "query", "type": "integer", "description": "Optional campaign filter"},
        ],
        "responses": {
            "200": {"description": "Agent queue returned", "examples": {"application/json": {"status": "success", "agent_id": 2, "count": 5, "queue": []}}},
            "400": {"description": "Missing agent_id", "examples": _err_example("agent_id is required.")},
        },
    },
    "smart_next_call": {
        "tags": ["Agent Management APIs"],
        "summary": "Get Smart Next Call recommendation",
        "description": "Recommends the next due follow-up callback first, or the highest propensity pending lead in the agent's queue.",
        "produces": ["application/json"],
        "parameters": [
            {"name": "agent_id", "in": "query", "type": "integer", "required": False, "description": "Agent ID (defaults to session user_id)"}
        ],
        "responses": {
            "200": {"description": "Recommended next customer", "examples": {"application/json": {"status": "success", "next_customer": {"customer_id": 21, "customer_name": "Neha Agarwal", "recommendation_reason": "Highest ML Propensity in Queue"}}}},
            "400": {"description": "Missing agent_id", "examples": _err_example("agent_id is required.")},
        },
    },

    # ------------------------------------------------------------------
    # 7. WORKLOAD ASSIGNMENT APIs
    # ------------------------------------------------------------------
    "preview_assignments": {
        "tags": ["Workload Assignment APIs"],
        "summary": "Preview balanced workload distribution",
        "description": "Simulates fair workload balancing across active agents (including unpredicted eligible customers) without saving to the database.",
        "consumes": ["application/json"],
        "produces": ["application/json"],
        "parameters": [
            {
                "name": "body",
                "in": "body",
                "required": True,
                "schema": {
                    "type": "object",
                    "required": ["campaign_id"],
                    "properties": {
                        "campaign_id": {"type": "integer", "example": 1},
                        "agent_ids": {"type": "array", "items": {"type": "integer"}, "example": [2, 3, 4]},
                        "max_per_agent": {"type": "integer", "example": 10},
                    },
                },
            }
        ],
        "responses": {
            "200": {"description": "Distribution preview", "examples": {"application/json": {"status": "success", "preview": {"campaign_id": 1, "total_unassigned_available": 0, "total_to_assign": 0, "agent_distributions": []}}}},
            "400": {"description": "Missing campaign_id or invalid campaign/agents", "examples": _err_example("campaign_id is required.")},
            "500": {"description": "Server error", "examples": _err_example("Preview failed.")},
        },
    },
    "distribute_assignments": {
        "tags": ["Workload Assignment APIs"],
        "summary": "Commit balanced workload distribution",
        "description": "Scores any unpredicted eligible customers via ML and persists balanced assignments across active agents with available capacity.",
        "consumes": ["application/json"],
        "produces": ["application/json"],
        "parameters": [
            {
                "name": "body",
                "in": "body",
                "required": True,
                "schema": {
                    "type": "object",
                    "required": ["campaign_id"],
                    "properties": {
                        "campaign_id": {"type": "integer", "example": 1},
                        "agent_ids": {"type": "array", "items": {"type": "integer"}},
                        "max_per_agent": {"type": "integer", "example": 10},
                    },
                },
            }
        ],
        "responses": {
            "200": {"description": "Workload distributed", "examples": {"application/json": {"status": "success", "message": "Workload distributed: 5 customer(s) assigned to agents."}}},
            "400": {"description": "Invalid request or all leads already assigned", "examples": _err_example("All prioritized customers for this campaign are already assigned.")},
            "500": {"description": "Server error", "examples": _err_example("Distribution failed.")},
        },
    },
    "list_assignments": {
        "tags": ["Workload Assignment APIs"],
        "summary": "List assignments and agent workload summary",
        "description": "Returns customer-to-agent assignments with campaign context, awaiting count, and per-agent capacity metrics.",
        "produces": ["application/json"],
        "parameters": [
            {"name": "campaign_id", "in": "query", "type": "integer", "description": "Filter by campaign ID"},
            {"name": "agent_id", "in": "query", "type": "integer", "description": "Filter by agent ID"},
            {"name": "status", "in": "query", "type": "string", "enum": ["pending", "in_progress", "completed"], "description": "Filter by assignment status"},
        ],
        "responses": {
            "200": {"description": "Assignments and workload summary", "examples": {"application/json": {"status": "success", "count": 27, "summary": {"total_assigned": 27, "pending": 16, "completed": 11, "awaiting_assignment": 0}, "assignments": []}}}
        },
    },
    "api_reassign_assignment": {
        "tags": ["Workload Assignment APIs"],
        "summary": "Manually reassign a customer to another active agent",
        "description": "Reassigns a non-completed assignment to a specified active calling agent.",
        "consumes": ["application/json"],
        "produces": ["application/json"],
        "parameters": [
            {"name": "assignment_id", "in": "path", "type": "integer", "required": True, "description": "Assignment ID"},
            {
                "name": "body",
                "in": "body",
                "required": True,
                "schema": {
                    "type": "object",
                    "required": ["agent_id"],
                    "properties": {"agent_id": {"type": "integer", "example": 3}},
                },
            },
        ],
        "responses": {
            "200": {"description": "Customer reassigned", "examples": {"application/json": {"status": "success", "message": "Customer reassigned to Priya Patel successfully."}}},
            "400": {"description": "Invalid agent, inactive agent, or completed assignment", "examples": _err_example("Cannot assign customer to inactive agent.")},
            "500": {"description": "Server error", "examples": _err_example("Reassignment failed.")},
        },
    },

    # ------------------------------------------------------------------
    # 8. CALL LOGS APIs
    # ------------------------------------------------------------------
    "log_call_outcome": {
        "tags": ["Call Logs APIs"],
        "summary": "Record a call disposition and optional follow-up",
        "description": "Logs call outcome, duration, and remarks; updates assignment status within the campaign; and creates a FollowUp when outcome is 'Follow-up Required'.",
        "consumes": ["application/json"],
        "produces": ["application/json"],
        "parameters": [
            {
                "name": "body",
                "in": "body",
                "required": True,
                "schema": {
                    "type": "object",
                    "required": ["customer_id", "call_outcome"],
                    "properties": {
                        "assignment_id": {"type": "integer", "example": 1},
                        "customer_id": {"type": "integer", "example": 1},
                        "agent_id": {"type": "integer", "example": 2},
                        "campaign_id": {"type": "integer", "example": 1},
                        "call_outcome": {
                            "type": "string",
                            "enum": ["Interested", "Not Interested", "Unreachable", "Follow-up Required", "Subscribed"],
                            "example": "Subscribed",
                        },
                        "duration_seconds": {"type": "integer", "example": 145},
                        "remarks": {"type": "string", "example": "Customer agreed to open a 12-month term deposit."},
                        "followup_date": {"type": "string", "example": "2026-12-05T15:30:00"},
                    },
                },
            }
        ],
        "responses": {
            "201": {"description": "Call outcome logged", "examples": {"application/json": {"status": "success", "message": "Call outcome logged successfully.", "call_log": {"id": 30, "call_outcome": "Subscribed"}}}},
            "400": {"description": "Invalid call outcome or missing required fields", "examples": _err_example("Invalid call outcome.")},
            "500": {"description": "Server error", "examples": _err_example("Failed to log call.")},
        },
    },
    "list_calls": {
        "tags": ["Call Logs APIs"],
        "summary": "List call history logs",
        "description": "Returns the latest call logs (up to 100) enriched with customer, agent, and campaign names.",
        "produces": ["application/json"],
        "parameters": [
            {"name": "agent_id", "in": "query", "type": "integer", "description": "Filter by agent ID"},
            {"name": "campaign_id", "in": "query", "type": "integer", "description": "Filter by campaign ID"},
        ],
        "responses": {
            "200": {"description": "Call logs list", "examples": {"application/json": {"status": "success", "count": 29, "calls": []}}}
        },
    },

    # ------------------------------------------------------------------
    # 9. FOLLOW-UP MANAGEMENT APIs
    # ------------------------------------------------------------------
    "list_followups": {
        "tags": ["Follow-up Management APIs"],
        "summary": "List scheduled and overdue follow-ups",
        "description": "Lists follow-up callbacks with overdue flags, customer info, agent name, and campaign name.",
        "produces": ["application/json"],
        "parameters": [
            {"name": "agent_id", "in": "query", "type": "integer", "description": "Filter by agent ID"},
            {"name": "campaign_id", "in": "query", "type": "integer", "description": "Filter by campaign ID"},
            {"name": "status", "in": "query", "type": "string", "enum": ["pending", "completed", "overdue", "cancelled"], "description": "Filter by follow-up status"},
        ],
        "responses": {
            "200": {"description": "Follow-ups list", "examples": {"application/json": {"status": "success", "count": 9, "followups": []}}}
        },
    },
    "resolve_followup": {
        "tags": ["Follow-up Management APIs"],
        "summary": "Mark a follow-up as completed",
        "description": "Updates a follow-up record status to 'completed' and records the resolution timestamp.",
        "produces": ["application/json"],
        "parameters": [
            {"name": "followup_id", "in": "path", "type": "integer", "required": True, "description": "Follow-up ID"}
        ],
        "responses": {
            "200": {"description": "Follow-up resolved", "examples": {"application/json": {"status": "success", "message": "Follow-up completed."}}},
            "404": {"description": "Follow-up not found", "examples": _err_example("Follow-up not found.")},
        },
    },

    # ------------------------------------------------------------------
    # 10. REPORTS AND ANALYTICS APIs
    # ------------------------------------------------------------------
    "api_campaign_performance": {
        "tags": ["Reports and Analytics APIs"],
        "summary": "Get detailed campaign performance report",
        "description": "Computes live database metrics for a campaign (customers, predictions, priority breakdown, calls, subscriptions, conversion rate, and agent breakdown).",
        "produces": ["application/json"],
        "parameters": [
            {"name": "campaign_id", "in": "path", "type": "integer", "required": True, "description": "Campaign ID"}
        ],
        "responses": {
            "200": {"description": "Campaign performance metrics and agent breakdown", "examples": {"application/json": {"status": "success", "performance": {"id": 1, "completed_calls": 23, "successful_subscriptions": 11, "conversion_rate": 47.83}, "agent_breakdown": []}}},
            "404": {"description": "Campaign not found", "examples": _err_example("Campaign not found")},
        },
    },
    "leader_dashboard_analytics": {
        "tags": ["Reports and Analytics APIs"],
        "summary": "Get Team Leader dashboard KPIs and analytics",
        "description": "Returns database-backed KPIs, priority distribution, call outcome distribution, agent workload/performance, campaign performance, and Needs Attention alerts.",
        "produces": ["application/json"],
        "parameters": [
            {"name": "campaign_id", "in": "query", "type": "integer", "description": "Optional campaign ID to scope dashboard analytics"}
        ],
        "responses": {
            "200": {
                "description": "Team Leader analytics payload",
                "examples": {
                    "application/json": {
                        "status": "success",
                        "analytics": {
                            "kpis": {"total_customers": 27, "active_campaigns": 16, "total_predictions": 402, "conversion_rate": 48.28},
                            "priority_distribution": {"High": 112, "Medium": 258, "Low": 32},
                            "campaign_performance": [],
                            "agent_workload": [],
                        },
                    }
                },
            }
        },
    },
    "agent_dashboard_analytics": {
        "tags": ["Reports and Analytics APIs"],
        "summary": "Get Calling Agent personal dashboard analytics",
        "description": "Returns personal queue metrics, completed calls, subscriptions, conversion rate, follow-ups due, and recent call history for an agent.",
        "produces": ["application/json"],
        "parameters": [
            {"name": "agent_id", "in": "query", "type": "integer", "description": "Agent ID (defaults to session user_id)"}
        ],
        "responses": {
            "200": {"description": "Agent analytics payload", "examples": {"application/json": {"status": "success", "agent_id": 2, "analytics": {"personal_kpis": {"total_assigned": 65, "calls_completed": 15, "conversion_rate": 53.33}, "recent_call_history": []}}}},
            "400": {"description": "Missing agent_id", "examples": _err_example("agent_id is required.")},
        },
    },
}
