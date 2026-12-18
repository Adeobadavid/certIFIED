#!/usr/bin/env python
"""
Training script for CertIFIED ML Pipeline
Trains models on historical session data
"""
import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from automation.ml_pipeline import CertMLPipeline

def main():
    print("=" * 60)
    print("CertIFIED ML Pipeline Training")
    print("=" * 60)
    
    # Initialize pipeline
    pipeline = CertMLPipeline()
    
    print("\n1. Loading training data from successful sessions...")
    pos_samples, neg_samples = pipeline.extract_training_data()
    print(f"  Positive samples (successful): {len(pipeline._positive_samples) if hasattr(pipeline, '_positive_samples') else 'N/A'}")
    print(f"  Negative samples (failed): {len(pipeline._negative_samples) if hasattr(pipeline, '_negative_samples') else 'N/A'}")
    
    # Train models
    print("\n2. Training models...")
    results = pipeline.train_models()
    
    print(f"\nTraining Results:")
    print(f"  Success Predictor - Train: {results['success_train']:.3f}, Test: {results['success_test']:.3f}")
    
    print("\nTraining complete! Models saved to models/cert_ml_pipeline.pkl")
    
    # Test prediction
    print("\n3. Testing predictions...")
    test_features = {
        'stage_name': 'survey',
        'url_contains': {'is_survey': True, 'is_quiz': False, 'is_lesson': False, 'is_certificate': False, 'is_completion': False, 'path_depth': 5},
        'has_observations': True,
        'observation_keys': ['choices', 'text'],
        'detail_length': 100,
        'has_observations_data': True
    }
    
    action, confidence = pipeline.predict_action({
        'stage_name': 'survey',
        'url_contains': {'is_survey': True, 'is_quiz': False, 'is_lesson': False, 'is_certificate': False, 'is_completion': False, 'path_depth': 5},
        'has_observations': True,
        'observation_keys': ['choices', 'text'],
        'detail_length': 100,
        'has_observations_data': True
    })
    print(f"Predicted action for survey: {action} (confidence: {confidence:.2f})")
    
    success, conf = pipeline.predict_success({
        'stage_name': 'survey',
        'url_contains': {'is_survey': True, 'is_quiz': False, 'is_lesson': False, 'is_certificate': False, 'is_completion': False, 'path_depth': 5},
        'has_observations': True,
        'observation_keys': ['choices', 'text'],
        'detail_length': 100,
        'has_observations_data': True
    })
    print(f"Predicted success: {success} (confidence: {conf:.2f})")
    
    print("\nDone! Model ready for integration.")

if __name__ == "__main__":
    main()