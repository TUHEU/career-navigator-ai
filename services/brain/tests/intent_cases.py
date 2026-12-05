"""Held-out phrasings for the offline intent model.

None of these may be copied into TEMPLATES / VALIDATION in brain/offline_assistant.py: they exist to
measure generalisation. "fallback" means the assistant must NOT claim a domain intent.
"""

CASES = [
    # greet / help / thanks
    ("good afternoon", "greet"), ("hello assistant how are you", "greet"), ("bonjour a tous", "greet"),
    ("heyyy", "greet"), ("what are you able to do", "help"), ("how can you help me", "help"),
    ("explain your features", "help"), ("tu peux faire quoi", "help"), ("ok thanks a lot", "thanks"),
    ("thank you so much", "thanks"), ("merci bien", "thanks"), ("awesome thanks", "thanks"),
    # location
    ("i am now in Essos", "location"), ("im at Bastos right now", "location"),
    ("currently located at Mvan", "location"), ("je suis actuellement a Mokolo", "location"),
    # profile
    ("i am skilled in python and git", "profile"), ("i know docker and sql", "profile"),
    ("my background is flutter and dart", "profile"), ("j ai appris python et git", "profile"),
    ("i can use linux and docker", "profile"), ("add sql to my profile", "profile"),
    # trip_route
    ("what is the quickest way from Bastos to Essos", "trip_route"),
    ("how do i travel from Mvan to Mokolo", "trip_route"),
    ("directions from Etoudi to Obili please", "trip_route"),
    ("how long does it take from Melen to Essos", "trip_route"),
    ("route from Bastos to Mvan at 6pm", "trip_route"),
    ("comment aller de Mokolo a Mvan", "trip_route"),
    ("fastest drive from Essos to the Airport", "trip_route"),
    ("get me from Obili to Bastos", "trip_route"),
    # trip_plan
    ("plan my errands Mokolo Mvan and Etoudi", "trip_plan"),
    ("what is the best sequence to visit Bastos Essos Mvan", "trip_plan"),
    ("i need to visit Melen Obili and Mvan starting from Bastos", "trip_plan"),
    ("order my stops Essos Mokolo Etoudi", "trip_plan"),
    ("planifie mes courses Bastos Mvan Essos", "trip_plan"),
    ("three stops Mvan Essos Obili what is the best order", "trip_plan"),
    # trip_departure
    ("what time should i leave Bastos for Essos", "trip_departure"),
    ("when is the best time to go from Mvan to Mokolo", "trip_departure"),
    ("which hour is best to avoid traffic Etoudi Mvan", "trip_departure"),
    ("a quelle heure partir de Bastos pour Mvan", "trip_departure"),
    ("when should i depart for the Airport to skip the jam", "trip_departure"),
    ("least traffic time Bastos to Mvan on a weekend", "trip_departure"),
    # career_path
    ("how can i become a mobile developer", "career_path"),
    ("what do i need to learn to be a backend developer", "career_path"),
    ("roadmap for becoming a data scientist", "career_path"),
    ("i want to become a security analyst", "career_path"),
    ("what skills are needed for devops engineer", "career_path"),
    ("comment devenir developpeur backend", "career_path"),
    ("learning path to ml engineer", "career_path"),
    ("guide me to become a full stack developer", "career_path"),
    # career_match
    ("which jobs suit me", "career_match"), ("show me jobs that fit my skills", "career_match"),
    ("what vacancies can i apply for", "career_match"), ("any job i am qualified for", "career_match"),
    ("quel emploi me correspond", "career_match"), ("match me to jobs", "career_match"),
    ("am i a good fit for open positions", "career_match"),
    # career_plan
    ("what should i study in 10 weeks", "career_plan"), ("i have 6 weeks what skills should i learn", "career_plan"),
    ("plan my next 3 months of study", "career_plan"), ("quoi apprendre en 5 semaines", "career_plan"),
    ("which skills to learn in 12 weeks to unlock more jobs", "career_plan"),
    ("best use of 8 weeks of study time", "career_plan"),
    # health_triage
    ("i have a fever and a sore throat", "health_triage"), ("my head hurts and i feel tired", "health_triage"),
    ("my baby has a rash and fever", "health_triage"), ("i keep vomiting should i be worried", "health_triage"),
    ("i have had diarrhea for two days", "health_triage"), ("j ai mal a la tete et de la fievre", "health_triage"),
    ("is chest pain dangerous", "health_triage"), ("i feel dizzy and weak", "health_triage"),
    ("my grandmother has cough and fever", "health_triage"), ("i have stomach pain since yesterday", "health_triage"),
    # health_clinic
    ("where is the closest hospital to Bastos", "health_clinic"), ("find me a clinic near Essos", "health_clinic"),
    ("nearest health centre to Mokolo", "health_clinic"), ("i need an emergency room near Mvan", "health_clinic"),
    ("ou est l hopital le plus proche de Melen", "health_clinic"), ("any hospital around Etoudi", "health_clinic"),
    # queue_recommend
    ("which counter for registration", "queue_recommend"), ("where do i queue to pay my fees", "queue_recommend"),
    ("shortest line for transcripts", "queue_recommend"), ("how long to wait for advising", "queue_recommend"),
    ("quel guichet pour les frais", "queue_recommend"), ("fastest counter for payments", "queue_recommend"),
    # queue_schedule
    ("how do we speed up the counters", "queue_schedule"), ("reorder the waiting tickets", "queue_schedule"),
    ("optimize how tickets are assigned", "queue_schedule"), ("students wait too long fix the queue", "queue_schedule"),
    ("reduce the waiting time at the desk", "queue_schedule"), ("organise les tickets en attente", "queue_schedule"),
    # out of domain -> fallback
    ("what is the capital of France", "fallback"), ("tell me a joke", "fallback"),
    ("who won the football match yesterday", "fallback"), ("write me a poem about the sea", "fallback"),
    ("what is two plus two", "fallback"), ("how do i bake a cake", "fallback"),
    ("what is the weather in Paris", "fallback"), ("translate good night into spanish", "fallback"),
    ("recommend a movie for tonight", "fallback"), ("how tall is mount everest", "fallback"),
    ("my password does not work", "fallback"), ("qui est le president", "fallback"),
    ("asdf qwerty", "fallback"), ("how much is a bitcoin", "fallback"),
]
