import logging
import re
from collections import defaultdict
from datetime import date, time, timedelta, datetime
from pathlib import Path
from uuid import uuid4
from zoneinfo import ZoneInfo

import streamlit as st
from langgraph.types import Command
from src.schemas import AcademicData, StudentPreferences, StudentProfile, Exam, Unavailability
from src.personas.matching import match_persona
from src.tools.preference_tools import validate_preferences, extract_preferences
from src.graphs.planning_graph import build_graph
from src.tools.export_tools import export_ics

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
    for key in ('result', 'config', 'decision', 'input_snapshot'):
        st.session_state.pop(key, None)

st.title('📚 Course Planning Tutor')
st.caption('Votre assistant intelligent de planification des révisions — GRP04')
try:
    base = AcademicData.model_validate_json(Path('output/academic_data.json').read_text(encoding='utf-8'))
except Exception as exc:
    st.error('Impossible de charger les données académiques.')
    st.exception(exc)
    st.stop()
if 'graph' not in st.session_state:
    st.session_state.graph = build_graph()
graph = st.session_state.graph
names = {sid: s.name for sid, s in base.subjects.items()}

with st.container(border=True):
    st.subheader('1. Profil et matières')
    student = st.text_input('Identifiant étudiant', 'demo')
    selected = st.multiselect('Matières à réviser', list(names), format_func=lambda x: f'{names[x]} ({x})')
    difficult = st.multiselect('Matières difficiles', selected, format_func=lambda x: names[x])
    a, b = st.columns(2)
    priority = a.selectbox('Priorité', ['balanced', 'deadline', 'weakness'], format_func=lambda x: {'balanced':'Équilibre', 'deadline':'Échéances proches', 'weakness':'Matières difficiles'}[x])
    style = b.selectbox('Organisation', ['flexible', 'structured'], format_func=lambda x: {'flexible':'Flexible', 'structured':'Structurée'}[x])
    with st.expander('Habitudes de révision (1–5)'):
        habits = {k: st.slider(label, 1, 5, 3, key=k) for k, label in {
            'urgency':'Je privilégie les échéances proches', 'difficulty':'Je privilégie les matières difficiles',
            'regularity':'Je préfère des horaires réguliers', 'balance':'Je souhaite équilibrer les matières',
            'flexibility':'Je préfère des horaires adaptables'}.items()}

with st.container(border=True):
    st.subheader('2. Disponibilités et examens')
    a, b = st.columns(2)
    start = a.date_input('Début', date.today(), format='DD/MM/YYYY')
    end = b.date_input('Fin', date.today()+timedelta(days=7), format='DD/MM/YYYY')
    a, b = st.columns(2)
    hours = a.number_input('Heures maximum par jour', .5, 12., 3., .5)
    duration = b.selectbox('Durée préférée des séances (minutes)', [30,60,90,120], index=1)
    a, b = st.columns(2)
    early = a.time_input('Première heure', time(8))
    late = b.time_input('Dernière heure', time(21))
    weekend = st.checkbox('Réviser le week-end', True)
    if not base.exams or not base.timetable:
        st.caption('Certaines dates d’examen ou données d’emploi du temps sont absentes du JSON. Complétez les informations connues.')
    exams = []
    for sid in selected:
        if st.checkbox(f'Examen connu : {names[sid]}', key='exam'+sid):
            a, b = st.columns(2)
            day = a.date_input('Date examen', end, key='date'+sid, format='DD/MM/YYYY')
            hour = b.time_input('Heure examen', time(9), key='hour'+sid)
            exams.append(Exam(subject_ids=[sid], start=datetime.combine(day, hour)))
    days = [start+timedelta(days=i) for i in range((end-start).days+1)] if start <= end else []
    blocked = st.multiselect('Journées indisponibles', days, format_func=day_label)
    unavailability = [Unavailability(start_date=d) for d in blocked]
    text = st.text_area('Contraintes supplémentaires en texte libre', placeholder='Ex. : je préfère réviser le matin.')

st.subheader('3. Génération intelligente')
st.caption('L’agent récupère les informations académiques, décompose les matières et optimise les créneaux. La génération peut prendre plusieurs minutes.')
if st.button('Générer un planning', type='primary'):
    clear_result()
    try:
        if not re.fullmatch(r'[A-Za-z0-9_-]{1,64}', student):
            raise ValueError('Identifiant invalide : utilisez des lettres, chiffres, tirets ou underscores.')
        if not selected:
            raise ValueError('Sélectionnez au moins une matière.')
        if end < start or late <= early:
            raise ValueError('Vérifiez les dates et les horaires de révision.')
        prefs = StudentPreferences(selected_subjects=selected, difficult_subjects=difficult, start_date=start, end_date=end, max_daily_hours=hours, earliest_time=early, latest_time=late, session_duration=duration, allow_weekend=weekend, priority=priority, organization_style=style, unavailability=unavailability, habits=habits)
        academic = base.model_copy(update={'exams': exams or base.exams})
        with st.spinner('Analyse des préférences…'):
            extracted = extract_preferences(text, prefs, names)
        if extracted.needs_clarification:
            st.warning('Veuillez préciser vos préférences : ' + ' ; '.join(extracted.clarification_questions))
            st.stop()
        prefs = extracted.preferences
        report = validate_preferences(prefs, academic)
        if not report.is_valid:
            raise ValueError(' ; '.join(report.violations))
        profile = StudentProfile(student_id=student, preferences=prefs, persona=match_persona(prefs))
        config = {'configurable': {'thread_id': str(uuid4())}}
        st.session_state.config = config
        with st.spinner('Récupération RAG, décomposition pédagogique et optimisation du planning…'):
            st.session_state.result = graph.invoke({'profile':profile, 'academic':academic}, config)
        st.session_state.input_snapshot = {'blocked': blocked, 'start': start, 'end': end}
    except Exception as exc:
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
            snapshot = st.session_state.get('input_snapshot', {})
            first = profile.preferences.start_date
            last = profile.preferences.end_date
            blocked_days = set(snapshot.get('blocked', []))
            exam_days = defaultdict(list)
            for exam in result['academic'].exams:
                exam_days[local(exam.start).date()].append(exam)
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
                        if day in blocked_days:
                            st.caption('Indisponible')
                        for exam in exam_days[day]:
                            label = ', '.join(names.get(sid,sid) for sid in exam.subject_ids)
                            st.warning(f'Examen {local(exam.start):%H:%M} — {label}')
                        for s in grouped[day]:
                            color = palette[s.subject_id]
                            label = html.escape(names.get(s.subject_id,s.subject_id))
                            objective = html.escape(s.objective)
                            st.markdown(f'<div style="border-left:4px solid {color};padding:8px;margin-bottom:8px;border-radius:4px;background:rgba(128,128,128,.09);overflow-wrap:anywhere"><small>{local(s.start):%H:%M} – {local(s.end):%H:%M}</small><br><b>{label}</b><br><small>{objective}</small></div>', unsafe_allow_html=True)
                        if not grouped[day] and not exam_days[day] and day not in blocked_days:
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
            st.write('Trace RAG et appels de tools')
            st.json(result.get('trace', []))
            st.write('Validation', schedule.validation.model_dump(mode='json'))
