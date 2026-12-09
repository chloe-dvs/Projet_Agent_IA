import logging
import re
import time
from collections import defaultdict
from datetime import timedelta
from uuid import uuid4
from zoneinfo import ZoneInfo

import streamlit as st
from langgraph.types import Command
from src.schemas import StudentPreferences, StudentProfile
from src.rag.academic_loader import load_academic_data
from src.ui.schedule_view import busy_blocks_by_day
from src.personas.matching import match_persona, derive_style
from src.tools.preference_tools import validate_preferences, extract_preferences
from src.graphs.planning_graph import build_graph
from src.tools.export_tools import export_ics
from src.utils.metrics import constraint_violation_rate, task_completion_rate, tool_calling_accuracy
from pydantic import ValidationError
from src.ui.preferences_form import render_preferences_form, rows_to_unavailability, save_calendar_file, format_validation_error

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)
st.set_page_config(page_title='Course Planning Tutor', page_icon='📚', layout='wide')
PARIS = ZoneInfo('Europe/Paris')
DAYS = ['Lundi', 'Mardi', 'Mercredi', 'Jeudi', 'Vendredi', 'Samedi', 'Dimanche']
COLORS = ['#2563eb', '#059669', '#9333ea', '#b45309', '#be185d', '#0891b2']
PERSONAS = {
    'Balanced': 'Un compromis entre urgence, difficulté, régularité et équilibre.',
    'Deadline-Driven': 'Priorité aux échéances proches.',
    'Improvement-Focused': 'Priorité aux matières difficiles.',
    'Structured': 'Préférence pour une organisation régulière.',
    'Flexible': 'Préférence pour des horaires adaptables.',
}

def local(dt):
    return dt.astimezone(PARIS) if dt.tzinfo else dt.replace(tzinfo=PARIS)

def day_label(d):
    return f'{DAYS[d.weekday()]} {d:%d/%m/%Y}'

def duration_label(minutes):
    h, m = divmod(int(minutes), 60)
    return f'{h} h {m:02d}' if h and m else (f'{h} h' if h else f'{m} min')

def clear_result():
    for key in ('result', 'config', 'decision', 'input_snapshot', 'understood', 'free_text_reading'):
        st.session_state.pop(key, None)

st.title('Course Planning Tutor')
st.caption('Votre assistant intelligent de planification des révisions — GRP04')
@st.cache_resource(show_spinner='Chargement des matières depuis ChromaDB…')
def load_base():
    return load_academic_data()

try:
    base = load_base()
except Exception as exc:
    st.error('Impossible de charger les données académiques depuis ChromaDB (output/chroma_db).')
    st.exception(exc)
    st.stop()
if 'graph' not in st.session_state:
    st.session_state.graph = build_graph()
graph = st.session_state.graph
names = {sid: s.name for sid, s in base.subjects.items()}

form = render_preferences_form(names)
student, selected, start, end = form['student'], form['selected'], form['start'], form['end']
exams = form['exams']

st.subheader('Génération du planning')
st.caption('L’agent récupère les informations académiques, décompose les matières et optimise les créneaux. La génération peut prendre plusieurs minutes.')
if st.button('Générer un planning', type='primary'):
    clear_result()
    progress = None
    try:
        if not re.fullmatch(r'[A-Za-z0-9_-]{1,64}', student):
            raise ValueError('Identifiant invalide : utilisez des lettres, chiffres, tirets ou underscores.')
        if not selected:
            raise ValueError('Sélectionnez au moins une matière.')
        if end < start or form['late'] <= form['early']:
            raise ValueError('Vérifiez les dates et les horaires de révision.')
        unavailability, table_errors = rows_to_unavailability(form['approx_rows'], form['approx_kind']) if form['approx_kind'] else ([], [])
        if table_errors:
            raise ValueError(' '.join(table_errors))
        calendar_path = None
        if form['calendar_kind']:
            if not form['calendar_bytes']:
                raise ValueError('Importez le fichier .ics, ou décochez les cases d’emploi du temps.')
            calendar_path = save_calendar_file(form['calendar_bytes'], student)
        priority, style = derive_style(form['habits'])
        prefs = StudentPreferences(
            selected_subjects=selected, difficult_subjects=form['difficult'], start_date=start, end_date=end,
            max_daily_hours=form['hours'], earliest_time=form['early'], latest_time=form['late'],
            session_duration=form['duration'], mix_subjects=form['mix'], priority=priority,
            organization_style=style, unavailability=unavailability, habits=form['habits'],
            calendar_path=calendar_path, calendar_kind=form['calendar_kind'])
        academic = base.model_copy(update={'exams': exams or base.exams})
        progress = st.progress(0.0, text='Analyse de ton texte libre…')
        extracted = extract_preferences(form['text'], prefs, names)
        progress.progress(0.03, text='Préférences comprises.')
        if extracted.needs_clarification:
            progress.empty()
            st.warning('Veuillez préciser vos préférences : ' + ' ; '.join(extracted.clarification_questions))
            st.stop()
        prefs = extracted.preferences
        st.session_state.understood = extracted.understood
        st.session_state.free_text_reading = {'translation': extracted.translation, 'rejected': extracted.rejected,
                                              'llm': extracted.llm_constraints, 'rules': extracted.rule_constraints}
        report = validate_preferences(prefs, academic)
        if not report.is_valid:
            raise ValueError(' ; '.join(report.violations))
        profile = StudentProfile(student_id=student, preferences=prefs, persona=match_persona(prefs))
        config = {'configurable': {'thread_id': str(uuid4())}}
        st.session_state.config = config
        # Génération en flux : les étapes remontent via report_progress (src/progress.py)
        final_state = None
        started = time.perf_counter()
        for mode, chunk in graph.stream({'profile': profile, 'academic': academic}, config,
                                        stream_mode=['custom', 'values']):
            if mode == 'custom' and 'progress' in chunk:
                progress.progress(chunk['progress'], text=chunk['label'])
            elif mode == 'values':
                final_state = chunk
        progress.empty()
        st.session_state.execution_time = time.perf_counter() - started
        st.session_state.result = final_state
        st.session_state.input_snapshot = {'start': start, 'end': end}
    except ValidationError as exc:
        if progress is not None:
            progress.empty()
        logger.warning('Preferences invalides : %s', exc)
        st.error('Certaines réponses du formulaire sont à corriger :\n\n' + '\n'.join(f'- {m}' for m in format_validation_error(exc)))
    except Exception as exc:
        if progress is not None:
            progress.empty()
        logger.exception('Planning generation failed')
        st.error(str(exc))
        with st.expander('Détails techniques'):
            st.exception(exc)

result = st.session_state.get('result')
decision = st.session_state.get('decision')
if decision == 'reject':
    st.info('Planning refusé. Vous pouvez générer un nouveau planning.')
elif decision == 'modify':
    st.info('Modifiez vos préférences ci-dessus, puis générez un nouveau planning.')
elif result:
    if result.get('error'):
        st.error(result['error'])
    elif 'schedule' in result:
        schedule = result['schedule']
        profile = result['profile']
        sessions = sorted(schedule.sessions, key=lambda s: local(s.start))
        total = sum((local(s.end)-local(s.start)).total_seconds()/60 for s in sessions)
        st.subheader('4. Votre planning personnalisé')
        if st.session_state.get('understood'):
            st.info('Ce que j’ai compris de votre texte libre :\n\n' + '\n'.join(f'- {u}' for u in st.session_state.understood))
            reading = st.session_state.get('free_text_reading')
            if reading:
                with st.expander('Comment l’agent a lu votre texte'):
                    st.markdown('**1. Traduction par le modèle** (phrases vérifiées contre votre texte, puis appliquées)')
                    st.markdown('\n'.join(f'- {t}' for t in reading['translation']) or '_Aucune phrase retenue._')
                    if reading['rejected']:
                        st.markdown('**Phrases du modèle rejetées** (non prouvées par votre texte)')
                        st.markdown('\n'.join(f'- {t}' for t in reading['rejected']))
                    st.caption(f"Contraintes apportées par le modèle : {reading['llm']} · "
                               f"complétées par les règles : {reading['rules']}")
        if schedule.approved:
            st.success('Planning approuvé.')
        elif result.get('__interrupt__'):
            st.info('Planning proposé : vérifiez les séances avant de prendre votre décision.')
        a,b,c,d = st.columns(4)
        a.metric('Persona', profile.persona.name)
        b.metric('Score d’optimisation', f'{schedule.score:.1%}')
        c.metric('Temps de révision', duration_label(total))
        d.metric('Séances', len(sessions))
        st.caption(PERSONAS.get(profile.persona.name, '') + ' Le score évalue le planning, pas votre niveau de maîtrise.')
        st.markdown('**Métriques d’évaluation du planning**')
        m1, m2, m3 = st.columns(3)
        m1.metric('CVR — Faisabilité', f"{constraint_violation_rate(schedule, profile.preferences, result['academic'].exams):.1f} %",
                  help='Contrôles échoués / contrôles effectués × 100 · cible : 0 %')
        m2.metric('TCR — Complétude', f'{task_completion_rate(schedule):.1f} %',
                  help='Tâches planifiées / tâches demandées × 100 · cible : 100 % si possible')
        m3.metric('PQS — Personnalisation', f'{schedule.score:.2f}',
                  help='C × (0,35 + 0,65 × Q) : couverture × qualité selon le persona · cible : proche de 1')
        if schedule.unscheduled_tasks:
            st.warning(f'{len(schedule.unscheduled_tasks)} tâche(s) non planifiée(s).')
            with st.expander('Tâches non planifiées'):
                for task in schedule.unscheduled_tasks:
                    st.write(getattr(task, 'title', str(task)))
        else:
            st.caption('Aucune tâche non planifiée.')
        grouped = defaultdict(list)
        totals = defaultdict(float)
        for s in sessions:
            grouped[local(s.start).date()].append(s)
            totals[s.subject_id] += (local(s.end)-local(s.start)).total_seconds()/60
        palette = {sid: COLORS[i % len(COLORS)] for i,sid in enumerate(totals)}
        agenda, table, stats = st.tabs(['Calendrier', 'Liste des séances', 'Répartition'])
        with agenda:
            import html
            first = profile.preferences.start_date
            last = profile.preferences.end_date
            busy = busy_blocks_by_day(profile.preferences, result['academic'])
            exam_days = defaultdict(list)
            for exam in result['academic'].exams:
                exam_days[local(exam.start).date()].append(exam)
            st.caption('Légende : séances de révision en couleur · ▒ cours et perso (importés) · '
                       '┊ plages estimées dans le tableau · examens en jaune.')
            week_start = first - timedelta(days=first.weekday())
            while week_start <= last:
                st.markdown(f'**Semaine du {week_start:%d/%m}**')
                cols = st.columns(7)
                for i,col in enumerate(cols):
                    day = week_start+timedelta(days=i)
                    with col:
                        st.markdown(f'**{DAYS[i]} {day:%d/%m}**')
                        if not first <= day <= last:
                            st.caption('Hors période')
                            continue
                        for exam in exam_days[day]:
                            label = ', '.join(names.get(sid,sid) for sid in exam.subject_ids)
                            st.warning(f'Examen {local(exam.start):%H:%M} — {label}')
                        items = []
                        for b in busy.get(day, []):
                            border = 'dashed' if b.estimated else 'solid'
                            hours = 'Toute la journée' if b.all_day else f'{b.start:%H:%M} – {b.end:%H:%M}'
                            detail = f'<br><small>{html.escape(b.detail)}</small>' if b.detail else ''
                            items.append((b.start, f'<div style="border:1px {border} rgba(128,128,128,.5);padding:6px 8px;margin-bottom:8px;border-radius:4px;background:repeating-linear-gradient(45deg,rgba(128,128,128,.10),rgba(128,128,128,.10) 6px,rgba(128,128,128,.04) 6px,rgba(128,128,128,.04) 12px);opacity:.85;overflow-wrap:anywhere"><small>{hours}</small><br><i>{html.escape(b.label)}</i>{detail}</div>'))
                        for s in grouped[day]:
                            color = palette[s.subject_id]
                            label = html.escape(names.get(s.subject_id,s.subject_id))
                            objective = html.escape(s.objective)
                            items.append((local(s.start), f'<div style="border-left:4px solid {color};padding:8px;margin-bottom:8px;border-radius:4px;background:rgba(128,128,128,.09);overflow-wrap:anywhere"><small>{local(s.start):%H:%M} – {local(s.end):%H:%M}</small><br><b>{label}</b><br><small>{objective}</small></div>'))
                        for _, block_html in sorted(items, key=lambda item: item[0]):
                            st.markdown(block_html, unsafe_allow_html=True)
                        if not items and not exam_days[day]:
                            st.caption('Libre')
                week_start += timedelta(days=7)
        with table:
            st.dataframe([{'Date':day_label(local(s.start).date()), 'Début':local(s.start).strftime('%H:%M'), 'Fin':local(s.end).strftime('%H:%M'), 'Matière':names.get(s.subject_id,s.subject_id), 'Objectif':s.objective} for s in sessions], hide_index=True, use_container_width=True)
        with stats:
            for sid, minutes in totals.items():
                st.write(f'{names.get(sid,sid)} — {duration_label(minutes)}')
                st.progress(minutes/total if total else 0.0)
        if not schedule.validation.is_valid:
            st.error('Planning invalide : ' + ' ; '.join(schedule.validation.violations))
        elif schedule.approved:
            st.download_button('Télécharger le calendrier ICS', export_ics(schedule,result['academic']), file_name='planning.ics', mime='text/calendar')
        elif result.get('__interrupt__'):
            a,b,c = st.columns(3)
            for col,label,choice in [(a,'Approuver','approve'),(b,'Refuser','reject'),(c,'Modifier','modify')]:
                if col.button(label, type='primary' if choice=='approve' else 'secondary'):
                    try:
                        with st.spinner('Traitement de votre décision…'):
                            st.session_state.result = graph.invoke(Command(resume=choice),st.session_state.config)
                        if not st.session_state.result.get('error'):
                            st.session_state.decision = choice
                        st.rerun()
                    except Exception as exc:
                        logger.exception('HITL resume failed')
                        st.error(str(exc))
        else:
            st.info('Aucun planning approuvable. Modifiez le formulaire et régénérez.')
        with st.expander('Observabilité de l’agent — détails techniques'):
            t1, t2 = st.columns(2)
            t1.metric('Tool Calling Accuracy', f"{tool_calling_accuracy(result.get('trace', [])):.0f} %",
                      help='Appels attendus, dans l’ordre / appels de tools effectués × 100')
            if st.session_state.get('execution_time') is not None:
                t2.metric('Execution Time', f"{st.session_state.execution_time:.1f} s",
                          help='Durée de génération du planning (graphe complet)')
            st.write('Trace RAG et appels de tools')
            st.json(result.get('trace', []))
            st.write('Validation', schedule.validation.model_dump(mode='json'))
