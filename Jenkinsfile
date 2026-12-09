pipeline {
    agent any

    environment {
        DOCKER_IMAGE = "amanksingh/project-bot"
        DOCKER_TAG   = "${env.BUILD_NUMBER}"
    }

    stages {
        stage('1. Checkout Code') {
            steps {
                checkout scm
            }
        }

        stage('2. Build Docker Image') {
            steps {
                script {
                    sh "docker build -t ${DOCKER_IMAGE}:${DOCKER_TAG} -t ${DOCKER_IMAGE}:latest ."
                }
            }
        }

        stage('3. Push Image to Docker Hub') {
            steps {
                withCredentials([usernamePassword(
                    credentialsId: 'dockerhub-creds',
                    usernameVariable: 'DOCKER_USER',
                    passwordVariable: 'DOCKER_PASS'
                )]) {
                    sh 'echo "$DOCKER_PASS" | docker login -u "$DOCKER_USER" --password-stdin'
                    sh "docker push ${DOCKER_IMAGE}:${DOCKER_TAG}"
                    sh "docker push ${DOCKER_IMAGE}:latest"
                }
            }
        }

        stage('4. Deploy Container on Docker') {
            steps {
                // Stop and remove old container if it exists, then launch the new one on port 8000
                sh 'docker stop project-bot-container || true'
                sh 'docker rm project-bot-container || true'
                sh "docker run -d --name project-bot-container -p 8000:8000 --restart unless-stopped ${DOCKER_IMAGE}:${DOCKER_TAG}"
            }
        }
    }

    post {
        always {
            sh 'docker logout'
        }
    }
}
