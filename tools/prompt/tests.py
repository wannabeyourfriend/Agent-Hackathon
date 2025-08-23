tests = {
    "adversarial": """Problem Description
In the field of machine learning, deep neural networks (DNNs), particularly convolutional neural networks (CNNs), have achieved state-of-the-art performance in image classification tasks. However, these models are vulnerable to adversarial attacks, where imperceptible perturbations are added to input images, causing misclassification. This problem aims to investigate the effects of various adversarial attack methods on model performance and evaluate the effectiveness of different defense mechanisms. Solving this problem requires extensive literature review, understanding of attack and defense strategies, data acquisition, experimental analysis, and logical reasoning.

# Specific Tasks for the Agent

## Literature Review:

Search for and summarize key research papers on adversarial attacks and defenses. Focus on seminal works and recent advancements.
Extract insights on attack algorithms and defense techniques.

## Data Acquisition:

Obtain a standard image dataset for experiments. Ensure data is preprocessed (e.g., normalized) for model training.

## Data Analysis:

Train a baseline CNN model on the chosen dataset (e.g., using TensorFlow or PyTorch).

## Implement common adversarial attack methods:

Fast Gradient Sign Method (FGSM)

Projected Gradient Descent (PGD)

Generate adversarial examples and measure the attack success rate (i.e., drop in model accuracy).

## Implement and test defense methods:

Adversarial training: Retrain the model with adversarial examples.

Other defenses like feature squeezing or gradient masking.

## Evaluate performance using metrics:

Clean accuracy: Accuracy on unperturbed test data.

Robust accuracy: Accuracy on adversarial examples.

Computational overhead (e.g., training time, inference speed).

## Reasoning and Conclusion:

Analyze the results to determine which defense method offers the best trade-off between robustness and clean accuracy.

Reason about why certain attacks are effective against specific models and how defenses mitigate them.

Draw conclusions on practical implications for deploying robust models in real-world applications.
"""
}