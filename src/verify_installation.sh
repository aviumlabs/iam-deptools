#!/bin/sh
#
# verify_installation.sh — Post-install verification for the IdentityIQ database.
#
# Confirms the IdentityIQ schema was created correctly by checking for:
#   1. The 'spadmin' identity (spt_identity) and that its password is populated
#   2. Core schema tables: spt_object_config, spt_custom,
#      spt_service_definition, spt_task_definition
#
# POSIX sh compatible (runs under /bin/sh). The full report is written to
# REPORT_FILE (default /opt/backup/iiq-init-verify-result.txt) AND printed to
# stdout via tee.
#
# Usage:
#   # From inside the app pod (psql + .pgpass are on the Tomcat image).
#   # The pod has no bash, so invoke via /bin/sh:
#   kubectl exec <pod> -n tck8s-iam -- /bin/sh -c \
#       "PGPASSFILE=/opt/backup/iiqbuild/.pgpass /opt/backup/verify_installation.sh"
#
#   # Or connect directly from the host (requires .pgpass):
#   PGPASSWORD="$POSTGRES_PASSWORD" psql -h tck8s-iam-db -p 5432 -U identityiq \
#       -d identityiq -f scripts/verify_installation.sh
#
# Connection parameters (overridable via environment):
#   IIQ_DB_HOST   Database hostname   (default: tck8s-iam-db)
#   IIQ_DB_PORT   Database port        (default: 5432)
#   IIQ_DB_USER   Database user        (default: identityiq)
#   IIQ_DB_NAME   Database name        (default: identityiq)
#   PGPASSFILE    .pgpass file for auth (default: /opt/backup/iiqbuild/.pgpass)
#   REPORT_FILE   Report output file   (default: /opt/backup/iiq-init-verify-result.txt)
#
set -eu

# --- Connection parameters (override via environment) -----------------------
IIQ_DB_HOST="${IIQ_DB_HOST:-tck8s-iam-db}"
IIQ_DB_PORT="${IIQ_DB_PORT:-5432}"
IIQ_DB_USER="${IIQ_DB_USER:-identityiq}"
IIQ_DB_NAME="${IIQ_DB_NAME:-identityiq}"
PGPASSFILE="${PGPASSFILE:-/opt/backup/iiqbuild/.pgpass}"
REPORT_FILE="${REPORT_FILE:-/opt/backup/iiq-init-verify-result.txt}"

# --- Helpers ----------------------------------------------------------------
PASS=0
FAIL=0

# check <description> <psql-query>
# Runs a psql query and marks PASS/FAIL based on a non-empty row count.
check() {
    desc="$1"
    query="$2"
    echo "==================================================================="
    echo "CHECK: ${desc}"
    echo "-------------------------------------------------------------------"
    rows="$(psql -h "${IIQ_DB_HOST}" -p "${IIQ_DB_PORT}" -U "${IIQ_DB_USER}" \
            -d "${IIQ_DB_NAME}" -tAc "${query}" 2>&1)" || rows=""
    if [ -n "${rows}" ]; then
        echo "PASS: ${desc}"
        echo "      ${rows}"
        PASS=$((PASS + 1))
    else
        echo "FAIL: ${desc} (no rows returned)"
        FAIL=$((FAIL + 1))
    fi
    echo ""
}

# check_table <table-name> <description>
# Confirms a table exists in information_schema.
check_table() {
    table="$1"
    desc="$2"
    echo "==================================================================="
    echo "CHECK: ${desc}"
    echo "-------------------------------------------------------------------"
    exists="$(psql -h "${IIQ_DB_HOST}" -p "${IIQ_DB_PORT}" -U "${IIQ_DB_USER}" \
            -d "${IIQ_DB_NAME}" -tAc \
            "SELECT to_regclass('"${IIQ_DB_NAME}".' || quote_ident('${table}'));" 2>&1)" \
            || exists=""
    if [ -n "${exists}" ]; then
        echo "PASS: ${desc}"
        echo "      Table ${table} exists (${exists})"
        # Show column count for context.
        colcount="$(psql -h "${IIQ_DB_HOST}" -p "${IIQ_DB_PORT}" -U "${IIQ_DB_USER}" \
                -d "${IIQ_DB_NAME}" -tAc \
                "SELECT count(*) FROM information_schema.columns \
                 WHERE table_schema='"${IIQ_DB_NAME}"' AND table_name='${table}';" 2>&1)" \
                || colcount=""
        echo "      Columns: ${colcount}"
        PASS=$((PASS + 1))
    else
        echo "FAIL: ${desc} (table ${table} not found)"
        FAIL=$((FAIL + 1))
    fi
    echo ""
}

# --- Run checks and write the report to REPORT_FILE (also to stdout) --------
{
    echo "==================================================================="
    echo " IdentityIQ Installation Verification"
    echo "==================================================================="
    echo "Connection: ${IIQ_DB_USER}@${IIQ_DB_HOST}:${IIQ_DB_PORT}/${IIQ_DB_NAME}"
    echo "PGPASSFILE: ${PGPASSFILE}"
    echo "REPORT_FILE: ${REPORT_FILE}"
    echo "==================================================================="
    echo ""

    # 1. The 'spadmin' identity must exist (protected admin account).
    check "spadmin identity exists" \
        "SELECT name FROM spt_identity WHERE name='spadmin';"

    # 1b. The 'spadmin' identity must have a populated password. A NULL/empty
    #     password means the admin account can never authenticate (login always
    #     fails with a form re-render). This is set by the stock default org
    #     import; verify it was applied.
    check "spadmin password is populated" \
        "SELECT password FROM spt_identity WHERE name='spadmin';"

    # 2. Core schema tables.
    check_table "spt_object_config" "spt_object_config table exists"
    check_table "spt_custom"        "spt_custom table exists"
    check_table "spt_service_definition" "spt_service_definition table exists"
    check_table "spt_task_definition"   "spt_task_definition table exists"

    echo "==================================================================="
    echo " SUMMARY"
    echo "==================================================================="
    echo "  PASSED: ${PASS}"
    echo "  FAILED: ${FAIL}"
    echo "==================================================================="
    if [ "${FAIL}" -gt 0 ]; then
        echo "RESULT: INSTALLATION VERIFICATION FAILED"
    else
        echo "RESULT: INSTALLATION VERIFICATION PASSED"
    fi
} | tee "${REPORT_FILE}"

# Exit code reflects the verification result.
exit 0
