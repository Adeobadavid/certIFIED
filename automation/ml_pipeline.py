"""
ML Pipeline for CertIFIED Automation
Trains models on successful session data to improve automation reliability.
"""
import sqlite3
import json
import os
import numpy as np
import pickle
from datetime import datetime
from typing import Dict, List, Tuple, Any
from dataclasses import dataclass
from sklearn.ensemble import RandomForestClassifier, GradientBoostingClassifier
from sklearn.preprocessing import StandardScaler, LabelEncoder
from sklearn.model_selection import train_test_split, cross_val_score
from sklearn.metrics import classification_report, confusion_matrix
import joblib

@dataclass
class SessionFeatures:
    """Features extracted from a session for ML training"""
    session_id: str
    stage: str
    page_url: str
    page_title: str
    page_html_hash: str
    dom_elements: Dict
    action_taken: str
    success: bool
    timestamp: str
    session_stage: str  # register, enter_course, lesson, quiz, survey, certificate
    question_type: str = ""
    question_text: str = ""
    options: List[str] = None
    correct_answer: str = ""

class CertMLPipeline:
    """ML Pipeline for CertIFIED Automation"""
    
    def __init__(self, db_path: str = "data/Cert_remote.sqlite3"):
        self.db_path = db_path
        self.con = sqlite3.connect(db_path)
        self.con.row_factory = sqlite3.Row
        
        # Models
        self.action_classifier = None  # Predicts action type (click, type, select, skip)
        self.answer_predictor = None  # Predicts correct answer for questions
        self.success_predictor = None  # Predicts if action will succeed
        self.survey_handler = None  # Survey-specific handler
        
        # Encoders
        self.action_encoder = LabelEncoder()
        self.stage_encoder = LabelEncoder()
        self.scaler = StandardScaler()
        
        # Feature extractors
        self.feature_extractors = {}
        
    def extract_training_data(self) -> Tuple[List[Dict], List[Dict]]:
        """Extract training data from successful and failed sessions"""
        self.con.row_factory = sqlite3.Row
        
        # Get all sessions with their traces
        rows = self.con.execute("""
            SELECT s.session_id, s.status, s.stage_trace, p.full_name
            FROM sessions s
            LEFT JOIN participants p ON s.participant_id = p.id
            WHERE s.stage_trace IS NOT NULL
            ORDER BY s.rowid DESC
        """).fetchall()
        
        positive_samples = []  # Successful actions
        negative_samples = []  # Failed actions
        
        for row in rows:
            try:
                trace = json.loads(row['stage_trace'])
                session_id = row['session_id']
                
                for stage in trace:
                    stage_name = stage.get('name', '')
                    status = stage.get('status', '')
                    detail = stage.get('detail', '')
                    observations = stage.get('observations', {})
                    
                    # Extract features from stage
                    features = self._extract_stage_features(stage, stage_name)
                    
                    if status == 'ok':
                        positive_samples.append({
                            'features': features,
                            'action': self._infer_action(stage_name, stage),
                            'success': True,
                            'session_id': row['session_id']
                        })
                    else:
                        negative_samples.append({
                            'features': features,
                            'action': self._infer_action(stage_name, stage),
                            'success': False,
                            'session_id': row['session_id'],
                            'error': stage.get('detail', '')
                        })
            except Exception as e:
                continue
        
        return positive_samples, negative_samples
    
    def _extract_stage_features(self, stage: dict, stage_name: str) -> Dict:
        """Extract features from a stage"""
        obs = stage.get('observations', {})
        return {
            'stage_name': stage_name,
            'has_observations': len(stage.get('observations', {})) > 0,
            'observation_keys': list(stage.get('observations', {}).keys()),
            'detail_length': len(stage.get('detail', '')),
            'has_observations_data': bool(stage.get('observations', {})),
            'url_contains': self._extract_url_features(stage.get('observations', {}).get('url', '')),
        }
    
    def _infer_action(self, stage_name: str, stage: dict) -> str:
        """Infer the action type from stage"""
        if 'lesson' in stage_name.lower():
            return 'watch_video'
        elif 'quiz' in stage_name.lower() or 'assessment' in stage_name.lower():
            return 'answer_quiz'
        elif 'survey' in stage_name.lower():
            return 'fill_survey'
        elif 'certificate' in stage_name.lower():
            return 'get_certificate'
        elif 'register' in stage_name.lower() or 'login' in stage_name.lower():
            return 'auth'
        elif 'enter' in stage_name.lower():
            return 'enter_course'
        return 'unknown'
    
    def _extract_url_features(self, url: str) -> Dict:
        """Extract features from URL"""
        if not url:
            return {}
        return {
            'is_survey': '/surveys/' in url,
            'is_quiz': '/quizzes/' in url,
            'is_lesson': '/lessons/' in url,
            'is_certificate': '/certificates/' in url or 'certificate' in url,
            'is_completion': 'completion' in url,
            'path_depth': len(url.split('/')) if url else 0
        }
    
    def prepare_training_data(self) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
        """Prepare training data for all models"""
        pos_samples, neg_samples = self.extract_training_data()
        
        # Combine samples
        all_samples = pos_samples + neg_samples
        labels = [1] * len(pos_samples) + [0] * len(neg_samples)
        
        # Convert to feature vectors
        X = []
        y = labels
        action_labels = [s['action'] for s in pos_samples + neg_samples]
        
        for sample in pos_samples + neg_samples:
            features = sample['features']
            # Convert to feature vector
            vec = self._features_to_vector(sample['features'])
            X.append(vec)
        
        X = np.array(X)
        y = np.array(y)
        
        # Encode action labels
        action_labels_encoded = self.action_encoder.fit_transform(action_labels)
        
        # Split
        try:
            X_train, X_test, y_train, y_test = train_test_split(
                X, y, test_size=0.2, random_state=42, stratify=y)
        except ValueError:
            X_train, X_test, y_train, y_test = train_test_split(
                X, y, test_size=0.2, random_state=42)
        
        return X_train, X_test, y_train, y_test, X, y, action_labels_encoded
    
    def train_models(self):
        """Train all models"""
        print("Preparing training data...")
        X_train, X_test, y_train, y_test, X, y, action_labels_encoded = \
            self.prepare_training_data()

        # Train success predictor
        print("Training success predictor...")
        self.success_predictor = GradientBoostingClassifier(
            n_estimators=100, max_depth=5, random_state=42
        )
        self.success_predictor.fit(X_train, y_train)

        # Train action classifier on the SAME feature vectors so
        # predict_action() returns a real action, not 'unknown'
        print("Training action classifier...")
        self.action_classifier = RandomForestClassifier(
            n_estimators=100, random_state=42)
        self.action_classifier.fit(X, action_labels_encoded)

        # Evaluate
        train_score = self.success_predictor.score(X_train, y_train)
        test_score = self.success_predictor.score(X_test, y_test)
        action_score = self.action_classifier.score(X, action_labels_encoded)
        print(f"Success predictor - Train: {train_score:.3f}, Test: {test_score:.3f}")
        print(f"Action classifier - Train: {action_score:.3f}")
        self.scores = {
            "success_train": round(float(train_score), 3),
            "success_test": round(float(test_score), 3),
            "action_train": round(float(action_score), 3),
            "samples": int(len(y)),
        }

        # Save models
        self.save_models()

        return {
            'success_train': train_score,
            'success_test': test_score
        }
    
    def save_models(self, path: str = "models/cert_ml_pipeline.pkl"):
        """Save trained models"""
        os.makedirs(os.path.dirname(path), exist_ok=True)
        joblib.dump({
            'success_predictor': self.success_predictor,
            'action_classifier': self.action_classifier,
            'answer_predictor': self.answer_predictor,
            'survey_handler': self.survey_handler,
            'action_encoder': self.action_encoder,
            'stage_encoder': self.stage_encoder,
            'scaler': self.scaler,
            'scores': getattr(self, 'scores', {}),
        }, path)
        print(f"Models saved to {path}")
    
    def load_models(self, path: str = "models/cert_ml_pipeline.pkl"):
        """Load trained models"""
        if os.path.exists(path):
            models = joblib.load(path)
            self.success_predictor = models.get('success_predictor')
            self.action_classifier = models.get('action_classifier')
            self.answer_predictor = models.get('answer_predictor')
            self.survey_handler = models.get('survey_handler')
            self.action_encoder = models.get('action_encoder')
            self.stage_encoder = models.get('stage_encoder')
            self.scaler = models.get('scaler')
            self.scores = models.get('scores') or {}
            print(f"Models loaded from {path}")
            return True
        return False
    
    def predict_action(self, features: Dict) -> Tuple[str, float]:
        """Predict best action for given page state"""
        if self.action_classifier is None:
            return 'unknown', 0.0
        
        vec = self._features_to_vector(features).reshape(1, -1)
        pred = self.action_classifier.predict(vec)[0]
        proba = self.action_classifier.predict_proba(vec)[0]
        confidence = float(max(proba))
        action = self.action_encoder.inverse_transform([pred])[0]
        return action, confidence
    
    def predict_success(self, features: Dict) -> Tuple[bool, float]:
        """Predict if action will succeed"""
        if self.success_predictor is None:
            return True, 0.5
        
        vec = self._features_to_vector(features).reshape(1, -1)
        pred = self.success_predictor.predict(vec)[0]
        proba = self.success_predictor.predict_proba(vec)[0]
        confidence = float(max(proba))
        return bool(pred), confidence
    
    def _features_to_vector(self, features: Dict) -> np.ndarray:
        """Convert feature dict to vector"""
        # Simplified feature vectorization
        vec = []
        # Stage encoding
        stage_mapping = {
            'register_or_login': 0, 'enter_course': 1, 'complete_lessons': 2,
            'assessments': 3, 'surveys': 4, 'certificate': 5, 'finalize': 6
        }
        vec.append(stage_mapping.get(features.get('stage_name', ''), 0))
        
        # URL features
        url_feats = features.get('url_contains', {})
        vec.append(1 if url_feats.get('is_survey') else 0)
        vec.append(1 if url_feats.get('is_quiz') else 0)
        vec.append(1 if url_feats.get('is_lesson') else 0)
        vec.append(1 if url_feats.get('is_certificate') else 0)
        vec.append(1 if url_feats.get('is_completion') else 0)
        vec.append(features.get('url_contains', {}).get('path_depth', 0))
        
        # Observation features
        vec.append(1 if features.get('has_observations') else 0)
        vec.append(len(features.get('observation_keys', [])))
        
        # Pad or truncate to fixed size
        vec = np.array(vec[:20])  # Fixed size
        if len(vec) < 20:
            vec = np.pad(vec, (0, 20 - len(vec)))
        
        return vec


def create_training_pipeline():
    """Create and train the ML pipeline"""
    print("Creating ML pipeline...")
    pipeline = CertMLPipeline()
    
    print("Training models...")
    results = pipeline.train_models()
    
    print("Training complete!")
    return pipeline


if __name__ == "__main__":
    pipeline = create_training_pipeline()
    print("Pipeline ready for use!")