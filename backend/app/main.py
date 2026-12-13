from fastapi import FastAPI

from .schemas import TicketAccepted, TicketCreate

app = FastAPI(
    title="TriagePilot AI API",
    description="Ticket intake API for the TriagePilot AI support workflow.",
    version="0.1.0",
)


@app.get("/health", tags=["system"])
def health() -> dict[str, str]:
    return {"status": "ok", "service": "triagepilot-api"}


@app.post("/tickets", response_model=TicketAccepted, status_code=202, tags=["tickets"])
def create_ticket(ticket: TicketCreate) -> TicketAccepted:
    """Accept a ticket and return an intake acknowledgement.

    Persistence and workflow dispatch are intentionally not implemented yet.
    """
    return TicketAccepted()
