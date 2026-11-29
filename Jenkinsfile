pipeline {
    agent any

    options {
        timestamps()
        buildDiscarder(logRotator(numToKeepStr: '10'))
    }

    environment {
        IMAGE = "devops-network-automation:${env.BUILD_NUMBER}"
    }

    stages {
        stage('Checkout') {
            steps {
                checkout scm
                sh 'git log -1 --oneline'
            }
        }

        stage('Entorno Python') {
            steps {
                sh '''
                    python3 -m venv .venv
                    . .venv/bin/activate
                    pip install -q -r requirements-dev.txt
                '''
            }
        }

        stage('Lint (flake8)') {
            steps {
                sh '. .venv/bin/activate && flake8 --max-line-length=100 app tests'
            }
        }

        stage('Pruebas (pytest)') {
            steps {
                sh '. .venv/bin/activate && python -m pytest -q'
            }
        }

        stage('Seguridad (bandit + pip-audit)') {
            steps {
                sh '''
                    . .venv/bin/activate
                    pip install -q bandit pip-audit
                    echo "=== bandit (analisis estatico) ==="
                    bandit -r app -ll || true
                    echo "=== pip-audit (dependencias) ==="
                    pip-audit -r requirements.txt || true
                '''
            }
        }

        stage('Docker build') {
            steps {
                sh 'docker build -t $IMAGE .'
            }
        }

        stage('Escaneo de imagen (Trivy)') {
            steps {
                sh '''
                    docker run --rm -v /var/run/docker.sock:/var/run/docker.sock \
                        aquasec/trivy:0.50.1 image --severity HIGH,CRITICAL \
                        --ignore-unfixed --exit-code 0 $IMAGE
                '''
            }
        }

        stage('Ejecutar contenedor') {
            steps {
                sh '''
                    mkdir -p reports
                    docker run --rm --user "$(id -u):$(id -g)" \
                        -v "$WORKSPACE/reports:/app/reports" $IMAGE --source demo
                '''
                archiveArtifacts artifacts: 'reports/*.json', allowEmptyArchive: true
            }
        }
    }

    post {
        always {
            script { env.RESULTADO = currentBuild.currentResult }
            withCredentials([
                string(credentialsId: 'webex-token', variable: 'WEBEX_TOKEN'),
                string(credentialsId: 'webex-room-id', variable: 'WEBEX_ROOM_ID')
            ]) {
                sh '''
                    curl -s -o /dev/null -w "Webex HTTP %{http_code}\\n" \
                        -X POST https://webexapis.com/v1/messages \
                        -H "Authorization: Bearer $WEBEX_TOKEN" \
                        --form-string "roomId=$WEBEX_ROOM_ID" \
                        --form-string "markdown=Jenkins **$JOB_NAME** #$BUILD_NUMBER: **$RESULTADO** - $BUILD_URL"
                '''
            }
        }
        success { echo 'Pipeline OK' }
        failure { echo 'Pipeline FALLO' }
    }
}
