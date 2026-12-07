# Optional inference image. The default path uses the managed sklearn image
# and installs src/requirements.txt from the model archive when the container
# starts. Build this only if serverless cold starts are too slow, then set
# sklearn_image_uri to the image you push to ECR in eu-west-2.
ARG SKLEARN_IMAGE=764974769150.dkr.ecr.eu-west-2.amazonaws.com/sagemaker-scikit-learn:1.4-2-cpu-py3
FROM ${SKLEARN_IMAGE}

COPY src/requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt
