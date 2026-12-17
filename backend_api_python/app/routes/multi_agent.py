"""Human API for the paper-only agent desk and strategy lab."""
from flask import g, jsonify, request

from app.openapi.blueprint import HumanBlueprint
from app.services.multi_agent import desk, lab
from app.utils.auth import login_required
from app.utils.logger import get_logger

multi_agent_blp = HumanBlueprint("multi_agent", __name__)
logger = get_logger(__name__)


@multi_agent_blp.route("", methods=["GET"])
@login_required
def get_multi_agent():
    """Read the caller's agent desk and strategy lab."""
    uid = int(g.user_id)
    try:
        response = jsonify(code=1, msg="success", data={"desk": desk.view(uid), "lab": lab.view(uid)})
    except Exception as error:
        logger.error("Agent desk view failed: %s", error, exc_info=True)
        return jsonify(code=0, msg="multiAgentUnavailable", data=None), 503
    response.headers["Cache-Control"] = "private, no-store"
    return response


@multi_agent_blp.route("/ideas/<int:idea_id>/decision", methods=["POST"])
@multi_agent_blp.doc(requestBody={"required": True, "content": {"application/json": {"schema": {
    "type": "object", "required": ["approve"], "properties": {"approve": {"type": "boolean"}}}}}})
@login_required
def decide_idea(idea_id):
    """Reject a tested idea, or start it in simulation. Live trading cannot be started here."""
    approve = (request.get_json(silent=True) or {}).get("approve")
    if not isinstance(approve, bool):
        return jsonify(code=0, msg="approve must be true or false", data=None), 400
    stage = lab.decide(int(g.user_id), idea_id, approve)
    if stage is None:
        return jsonify(code=0, msg="notWaiting", data=None), 409
    return jsonify(code=1, msg="success", data={"stage": stage})
