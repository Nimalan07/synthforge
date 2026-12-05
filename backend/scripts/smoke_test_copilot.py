from app.services.copilot.graph import ask_copilot


def main():
    question = (
        "Explain Gaussian Copula synthetic data generation "
        "and why it is not automatically differentially private."
    )
    print("\nQuestion:")
    print(question)
    print("\nSYNTHFORGE AI Copilot:")
    answer = ask_copilot(question)
    print(answer)


if __name__ == "__main__":
    main()
