import os
from uuid import UUID
from flask import Flask, jsonify, request
from supabase import create_client, Client
from postgrest import APIError
from dotenv import load_dotenv

load_dotenv()

app = Flask(__name__)

supabase: Client = create_client(
    os.environ.get("SUPABASE_URL"),
    os.environ.get("SUPABASE_PUBLISHABLE_KEY")
)


@app.after_request
def add_cors_headers(response):
    response.headers["Access-Control-Allow-Origin"] = "*"
    response.headers["Access-Control-Allow-Headers"] = "Content-Type, Authorization"
    response.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
    return response


@app.errorhandler(APIError)
def handle_supabase_error(error):
    return jsonify({"error": error.message}), 500


def supabase_error(error):
    message = getattr(error, "message", str(error))
    return jsonify({"error": message}), 500


def is_valid_uuid(value):
    if not isinstance(value, str):
        return False
    try:
        UUID(value)
    except ValueError:
        return False
    return True


@app.route('/')
def index():
    try:
        response = supabase.table('users').select("*").execute()
    except APIError as error:
        return f'<p>Error loading users: {error.message}</p>'

    users = response.data

    html = '<h1>Users</h1><ul>'
    for user in users:
        html += f'<li>{user["email"]}</li>'
    html += '</ul>'

    return html


@app.route('/api/events', methods=['GET', 'OPTIONS'])
def get_events():
    if request.method == 'OPTIONS':
        return '', 204

    try:
        response = supabase.table('events').select("*").execute()
        return jsonify(response.data), 200
    except APIError as error:
        return supabase_error(error)


@app.route('/api/events/<event_id>', methods=['GET', 'OPTIONS'])
def get_event(event_id):
    if request.method == 'OPTIONS':
        return '', 204

    if not is_valid_uuid(event_id):
        return jsonify({"error": "event_id must be a valid UUID"}), 400

    try:
        response = supabase.table('events').select("*").eq("id", event_id).execute()
        if not response.data:
            return jsonify({"error": "Event not found"}), 404
        return jsonify(response.data[0]), 200
    except APIError as error:
        return supabase_error(error)


@app.route('/api/registrations', methods=['POST', 'OPTIONS'])
def create_registration():
    if request.method == 'OPTIONS':
        return '', 204

    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        return jsonify({"error": "Request body must be a JSON object"}), 400

    user_id = body.get("user_id")
    event_id = body.get("event_id")

    if not user_id or not event_id:
        return jsonify({"error": "user_id and event_id are required"}), 400
    if not is_valid_uuid(user_id) or not is_valid_uuid(event_id):
        return jsonify({"error": "user_id and event_id must be valid UUIDs"}), 400

    try:
        user = supabase.table('users').select("id").eq("id", user_id).execute()
        if not user.data:
            return jsonify({"error": "User not found"}), 404

        event_response = supabase.table('events').select("id,capacity,status").eq("id", event_id).execute()
        if not event_response.data:
            return jsonify({"error": "Event not found"}), 404

        event = event_response.data[0]
        if event.get("status") != "open":
            return jsonify({"error": "Event is not open for registration"}), 409

        existing = (
            supabase.table('registrations')
            .select("id")
            .eq("user_id", user_id)
            .eq("event_id", event_id)
            .execute()
        )
        if existing.data:
            return jsonify({"error": "User is already registered for this event"}), 409

        registrations = (
            supabase.table('registrations')
            .select("id", count="exact")
            .eq("event_id", event_id)
            .execute()
        )
        registration_count = registrations.count if registrations.count is not None else len(registrations.data)
        if registration_count >= event["capacity"]:
            return jsonify({"error": "Event is at capacity"}), 409

        created = (
            supabase.table('registrations')
            .insert({"user_id": user_id, "event_id": event_id})
            .execute()
        )
        if not created.data:
            return jsonify({"error": "Registration could not be created"}), 500

        return jsonify(created.data[0]), 201
    except APIError as error:
        return supabase_error(error)


@app.route('/api/me/registrations', methods=['GET', 'OPTIONS'])
def get_my_registrations():
    if request.method == 'OPTIONS':
        return '', 204

    user_id = request.args.get("user_id")
    if not user_id:
        return jsonify({"error": "user_id query parameter is required"}), 400
    if not is_valid_uuid(user_id):
        return jsonify({"error": "user_id must be a valid UUID"}), 400

    try:
        response = (
            supabase.table('registrations')
            .select("*, events(*)")
            .eq("user_id", user_id)
            .execute()
        )
        return jsonify(response.data), 200
    except APIError as error:
        return supabase_error(error)


@app.route('/api/events/<event_id>/registrations', methods=['GET', 'OPTIONS'])
def get_event_registrations(event_id):
    if request.method == 'OPTIONS':
        return '', 204

    if not is_valid_uuid(event_id):
        return jsonify({"error": "event_id must be a valid UUID"}), 400

    try:
        event = supabase.table('events').select("id").eq("id", event_id).execute()
        if not event.data:
            return jsonify({"error": "Event not found"}), 404

        response = (
            supabase.table('registrations')
            .select("*, users(id,email,role)")
            .eq("event_id", event_id)
            .execute()
        )
        return jsonify(response.data), 200
    except APIError as error:
        return supabase_error(error)

if __name__ == '__main__':
    app.run(debug=True)