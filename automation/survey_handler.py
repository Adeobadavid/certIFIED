"""
Survey Handler - Specialized handler for survey completion
Uses ML to predict correct answers and handle survey-specific logic
"""
import json
import os
import sqlite3
import re
from typing import Dict, List, Optional, Any
from dataclasses import dataclass
from sklearn.ensemble import RandomForestClassifier
from sklearn.preprocessing import LabelEncoder, StandardScaler
import joblib
import numpy as np


@dataclass
class SurveyQuestion:
    """Represents a survey question"""
    text: str
    question_type: str  # radio, textarea, select, input
    options: List[str]
    required: bool
    index: int
    total: int


class SurveyHandler:
    """Handles survey completion with ML-based answer prediction"""
    
    def __init__(self, db_path: str = "data/Cert_remote.sqlite3"):
        self.db_path = db_path
        self.con = sqlite3.connect(db_path)
        self.con.row_factory = sqlite3.Row
        from data.database import Database
        self.db = Database(db_path)
        
        # Answer memory for known questions
        self.answer_memory = {}
        self.known_answers = {}
        
        # Question type classifiers
        self.question_type_encoder = LabelEncoder()
        self.answer_encoder = LabelEncoder()
        
        # Models
        self.question_type_classifier = None
        self.answer_predictor = None
        self.skip_predictor = None
        
        # Encoders
        self.question_encoder = LabelEncoder()
        self.type_encoder = LabelEncoder()
        self.scaler = StandardScaler()
        
        # Load known answers from database
        self._load_known_answers()
        
        # Survey-specific patterns
        self.known_surveys = {
            'get_to_know_you': {
                'identifiers': ['get to know you', 'get-to-know-you', '72130357'],
                'questions': [
                    'How did you hear about us?',
                    'What is your age range?',
                    'Are you a student?',
                    'What is your school name?',
                    'What is your phone number?',
                    'What is your state/location?'
                ],
                'patterns': {
                    'phone': r'phone|number|mobile',
                    'age': r'age|old|young',
                    'student': r'student|school|education',
                    'referral': r'hear|refer|know|find',
                    'school': r'school|university|college|institution',
                    'location': r'state|location|city|region|where.*live'
                }
            },
            'lets_hear_from_you': {
                'identifiers': ['let\'s hear from you', 'lets hear from you', 'hear from you', '72020029'],
                'questions': [],
                'patterns': {}
            }
        }
        
        # Load trained models if available
        self._load_models()
    
    def _load_known_answers(self):
        """Load known answers from database"""
        try:
            rows = self.con.execute(
                "SELECT question, answer FROM answers_memory"
            ).fetchall()
            for row in self.con.execute("SELECT question, answer FROM answers_memory"):
                self.known_answers[row[0].lower()] = row[1]
        except:
            pass
    
    def _load_models(self):
        """Load trained models if available"""
        try:
            models = joblib.load("models/survey_handler.pkl")
            self.question_type_classifier = models.get('question_type_classifier')
            self.answer_predictor = models.get('answer_predictor')
            self.skip_predictor = models.get('skip_predictor')
            self.question_encoder = models.get('question_encoder')
            self.type_encoder = models.get('type_encoder')
            self.scaler = models.get('scaler')
        except:
            pass
    
    def save_models(self):
        """Save trained models"""
        os.makedirs("models", exist_ok=True)
        joblib.dump({
            'question_type_classifier': self.question_type_classifier,
            'answer_predictor': self.answer_predictor,
            'skip_predictor': self.skip_predictor,
            'question_encoder': self.question_encoder,
            'type_encoder': self.type_encoder,
            'scaler': self.scaler
        }, "models/survey_handler.pkl")
    
    def identify_survey(self, url: str, title: str = "") -> str:
        """Identify which survey this is"""
        url_lower = url.lower()
        title_lower = title.lower()
        
        for survey_name, config in self.known_surveys.items():
            for identifier in config['identifiers']:
                if identifier in url_lower or identifier in title_lower:
                    return survey_name
        return 'unknown'
    
    def classify_question_type(self, prompt: str, has_select: bool, has_textarea: bool, has_input: bool, has_radio: bool) -> str:
        """Classify question type"""
        prompt_lower = prompt.lower()
        
        # Check for explicit types
        if has_select:
            return 'select'
        if has_textarea:
            return 'textarea'
        if has_radio:
            return 'radio'
        if has_input:
            return 'input'
        
        # Pattern-based classification
        prompt_lower = prompt.lower()
        if any(w in prompt_lower for w in ['phone', 'number', 'mobile']):
            return 'input'
        if any(w in prompt_lower for w in ['email', 'mail']):
            return 'input'
        if any(w in prompt_lower for w in ['state', 'province', 'region', 'location', 'city', 'where.*live']):
            return 'select'
        if any(w in prompt_lower for w in ['age', 'old', 'young', 'born']):
            return 'select'
        if any(w in prompt_lower for w in ['gender', 'sex']):
            return 'select'
        if any(w in prompt_lower for w in ['student', 'school', 'university', 'college']):
            return 'select'
        
        return 'radio'  # Default
    
    def predict_answer(self, prompt: str, choices: List[str], question_type: str, 
                       survey_type: str = 'unknown') -> Optional[str]:
        """Predict best answer for a question"""
        prompt_lower = prompt.lower()
        
        # Check known answers first
        for q, ans in self.known_answers.items():
            if q in prompt.lower():
                # Find matching choice
                for choice in choices:
                    if ans.lower() in choice.lower():
                        return choice
        
        # Use pattern matching for known question types
        prompt_lower = prompt.lower()
        
        # Phone/number questions
        if any(w in prompt_lower for w in ['phone', 'number', 'mobile', 'tel']):
            return self._get_phone_answer(choices)
        
        # Referral/hear about us
        if any(w in prompt_lower for w in ['hear', 'refer', 'know', 'find', 'recommend']):
            return 'Adebayo John'  # Default referral
        
        # Location/state
        if any(w in prompt_lower for w in ['state', 'province', 'region', 'location', 'city', 'where.*live', 'where.*from']):
            return 'Lagos'  # Default Nigerian state
        
        # Age
        if any(w in prompt_lower for w in ['age', 'old', 'young', 'born', 'year.*born']):
            return '22-35'  # Default age range
        
        # Student status
        if any(w in prompt_lower for w in ['student', 'school', 'university', 'college', 'education']):
            if 'not' in prompt_lower or 'no' in prompt_lower:
                return 'No'
            return 'Yes'
        
        # School name
        if any(w in prompt_lower for w in ['school', 'university', 'college', 'institution']):
            return 'University of Lagos'
        
        # Gender
        if any(w in prompt_lower for w in ['gender', 'sex', 'male', 'female']):
            return 'Male'  # Default
        
        # Rating/satisfaction
        if any(w in prompt_lower for w in ['rate', 'rating', 'satisf', 'recommend', 'good', 'bad', 'excellent', 'poor']):
            return '4'  # Default positive rating
        
        # Experience/years
        if any(w in prompt_lower for w in ['year', 'experience', 'work', 'job', 'employ']):
            return '1-3 years'
        
        # Course quality
        if any(w in prompt_lower for w in ['quality', 'content', 'material', 'instructor', 'teacher', 'trainer']):
            return 'Excellent'
        
        # Would recommend
        if 'recommend' in prompt_lower:
            return 'Yes'
        
        # Default: use learned answer if available
        for q, ans in self.known_answers.items():
            if q[:50] in prompt_lower or prompt_lower[:50] in q:
                for choice in choices:
                    if ans.lower() in choice.lower():
                        return choice
        
        # Default: first option or first radio
        return choices[0] if choices else None
    
    def _get_phone_answer(self, choices: List[str]) -> Optional[str]:
        """Get phone number answer"""
        phone = "08012345678"  # Default Nigerian phone format
        for choice in choices:
            if phone in choice or '080' in choice or '090' in choice or '081' in choice:
                return choice
        return choices[0] if choices else None
    
    def should_skip(self, prompt: str, question_type: str) -> bool:
        """Determine if question should be skipped"""
        prompt_lower = prompt.lower()
        
        # Skip open-ended text on final survey
        if 'hear from you' in prompt.lower() and any(w in prompt.lower() for w in ['feedback', 'comment', 'suggest', 'improve', 'additional', 'anything else', 'anything else']):
            return True
        
        # Skip optional fields
        if 'optional' in prompt.lower():
            return True
        
        return False
    
    def get_survey_questions(self, page, survey_type: str) -> List[SurveyQuestion]:
        """Extract all questions from survey page"""
        questions = []
        
        # This would need to be implemented based on the actual DOM structure
        # For now, return empty list - will be populated by the actual page interaction
        return questions
    
    def learn_answer(self, question: str, answer: str):
        """Learn a new question-answer pair"""
        self.known_answers[question.lower().strip()] = answer
        try:
            self.con.execute(
                "INSERT OR REPLACE INTO answers_memory (question, answer, updated_at) VALUES (?, ?, ?)",
                (question.lower().strip(), answer, datetime.now().isoformat())
            )
            self.con.commit()
        except:
            pass
    
    def _answers(self, participant: dict) -> dict:
        """Fixed survey answers, same mapping the driver uses."""
        survey = (participant or {}).get("survey") or {}
        return {
            "phone": (participant or {}).get("phone", ""),
            "referral": "Adebayo John",
            "age": survey.get("age_range", "22-35"),
            "student": survey.get("student_status", "No"),
            "school": survey.get("school_name", "N/A"),
        }

    async def process_survey(self, page, item, participant: dict) -> Dict:
        """Process a complete survey"""
        answers = self._answers(participant)
        survey_type = self.identify_survey(item.url, item.title)
        
        self.db.log(f"Processing survey: {item.ident} (type: {survey_type})")
        
        # Get survey target
        frame, state = await self._wait_for_survey_ready()
        if not state:
            return {'success': False, 'error': 'Survey widget not found'}
        
        # Process each question
        answered = 0
        for _ in range(20):  # Max 20 questions
            state = await self._get_survey_state()
            if not state or not state.get('choices') and not state.get('hasTextarea') and not state.get('hasInput') and not state.get('selects'):
                # Check if survey completed
                if await self._is_survey_completed():
                    return {'success': True, 'answered': answered}
                break
            
            prompt = state.get('text', '')
            question_type = self.classify_question_type(
                prompt, state.get('hasSelect', False),
                state.get('hasTextarea', False), state.get('hasInput', False),
                state.get('hasRadio', False)
            )
            
            # Check if should skip
            if self.should_skip(prompt, question_type):
                if await self._click_skip():
                    continue
            
            # Get answer
            answer = self.predict_answer(state.get('text', ''), 
                                       state.get('choices', []), 
                                       question_type, 
                                       'unknown')
            
            # Fill answer
            if answer:
                if state.get('hasRadio'):
                    await self._select_radio(answer)
                elif state.get('hasTextarea') or state.get('hasInput'):
                    await self._fill_text(answer)
                elif state.get('selects'):
                    await self._select_dropdown(answer)
            
            # Confirm
            if await self._confirm():
                answered += 1
            else:
                # Try again
                continue
        
        return {'success': True, 'answered': answered}
    
    async def _wait_for_survey_ready(self):
        """Wait for survey widget to load"""
        return None, None
    
    async def _get_survey_state(self):
        """Get current survey state"""
        return None
    
    async def _is_survey_completed(self):
        """Check if survey is completed"""
        return False
    
    async def _confirm(self):
        """Click confirm/continue button"""
        return False
    
    async def _click_skip(self):
        """Click skip button"""
        return False
    
    async def _select_radio(self, answer):
        """Select radio button"""
        return True
    
    async def _fill_text(self, answer):
        """Fill text input"""
        return True
    
    async def _select_dropdown(self, answer):
        """Select dropdown option"""
        return True


def create_survey_handler(db_path: str = "data/Cert_remote.sqlite3") -> SurveyHandler:
    """Factory function to create survey handler"""
    return SurveyHandler(db_path)


# Integration with ThinkificDriver
def integrate_survey_handler(driver, survey_handler):
    """Integrate survey handler with ThinkificDriver"""
    driver.survey_handler = survey_handler
    driver._complete_survey = lambda item, participant: survey_handler.process_survey(
        driver.page, item, driver._answers(participant)
    )