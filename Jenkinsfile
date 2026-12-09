
pipeline {
    agent any

    environment {
        DOCKER_IMAGE = "amanksingh/project-bot"
        DOCKER_TAG = "${BUILD_NUMBER}"
    }

    stages {

        stage('1. Checkout GitHub') {
            steps {
                checkout scm
            }
        }

        stage('2. Build Docker Image') {
            steps {
                sh '''
                    docker build \
                    -t ${DOCKER_IMAGE}:${DOCKER_TAG} \
                    -t ${DOCKER_IMAGE}:latest .
                '''
            }
        }

        stage('3. Push to Docker Hub') {
            steps {
                withCredentials([
                    usernamePassword(
                        credentialsId: 'dockerhub-creds',
                        usernameVariable: 'DOCKER_USER',
                        passwordVariable: 'DOCKER_PASS'
                    )
                ]) {
                    sh '''
                        printf '%s' "$DOCKER_PASS" |
                        docker login -u "$DOCKER_USER" --password-stdin

                        docker push ${DOCKER_IMAGE}:${DOCKER_TAG}
                        docker push ${DOCKER_IMAGE}:latest
                    '''
                }
            }
        }

        stage('4. Deploy to Kubernetes') {
            steps {
                withCredentials([
                    file(
                        credentialsId: 'kubeconfig',
                        variable: 'KUBECONFIG'
                    )
                ]) {
                    sh '''
                        echo "Checking Kubernetes connection..."
                        kubectl get nodes

                        echo "Updating Deployment image..."
                        kubectl set image deployment/project-bot \
                        project-bot=${DOCKER_IMAGE}:${DOCKER_TAG}

                        echo "Waiting for rollout..."
                        kubectl rollout status deployment/project-bot \
                        --timeout=180s

                        echo "Checking Pods..."
                        kubectl get pods

                        echo "Checking Services..."
                        kubectl get services
                    '''
                }
            }
        }
    }

    post {
        always {
            sh 'docker logout || true'
        }
    }
}
