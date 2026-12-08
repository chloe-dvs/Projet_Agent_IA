import logging
from langgraph.graph import StateGraph, START, END
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import interrupt
from src.graphs.state import PlanningState
from src.agents.planning_agent import plan
from src.tools.export_tools import save_approved
from src.progress import report_progress

logger = logging.getLogger(__name__)


def generate(state):
    try:
        schedule, trace = plan(state['profile'], state['academic'])
        report_progress(1.0, 'Planning prêt.')
        logger.info('Tool calls: %s; valid=%s', trace, schedule.validation.is_valid)
        return {'schedule': schedule, 'trace': trace, 'error': ''}
    except Exception as exc:
        logger.exception('Planning failed')
        return {'error': str(exc)}


def review(state):
    decision = interrupt({'schedule': state['schedule'].model_dump(mode='json')})
    return {'decision': decision}


def save(state):
    if state.get('decision') != 'approve':
        raise ValueError('Approval required')
    schedule = state['schedule'].model_copy(update={'approved': True})
    save_approved(state['profile'], schedule, state['academic'])
    return {'schedule': schedule}


def build_graph():
    graph = StateGraph(PlanningState)
    graph.add_node('generate', generate)
    graph.add_node('review', review)
    graph.add_node('save', save)
    graph.add_edge(START, 'generate')
    graph.add_conditional_edges('generate', lambda s: 'review' if not s.get('error') and s['schedule'].validation.is_valid and s['schedule'].sessions else END, {'review':'review', END:END})
    graph.add_conditional_edges('review', lambda s: 'save' if s['decision']=='approve' else END, {'save':'save', END:END})
    graph.add_edge('save', END)
    return graph.compile(checkpointer=InMemorySaver())
