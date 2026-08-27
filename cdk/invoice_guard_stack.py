from aws_cdk import BundlingOptions, CfnOutput, Duration, RemovalPolicy, Stack
from aws_cdk import aws_apigatewayv2 as apigwv2
from aws_cdk import aws_apigatewayv2_integrations as integrations
from aws_cdk import aws_dynamodb as dynamodb
from aws_cdk import aws_lambda as _lambda
from constructs import Construct
import os


class InvoiceGuardStack(Stack):
    """
    Serverless stack for the invoice guard service:
    API Gateway (HTTP API) -> Lambda (FastAPI via Mangum) -> DynamoDB.

    Deliberately mirrors Tank Payments' own stated stack (Lambda, DynamoDB,
    CDK) rather than a generic setup, since the point of this project is to
    be deployable into something that looks like their environment, not a
    toy that only runs locally.
    """

    def __init__(self, scope: Construct, construct_id: str, **kwargs) -> None:
        super().__init__(scope, construct_id, **kwargs)

        table = dynamodb.Table(
            self,
            "InvoiceTable",
            table_name="tank-invoice-guard",
            partition_key=dynamodb.Attribute(
                name="pk", type=dynamodb.AttributeType.STRING
            ),
            sort_key=dynamodb.Attribute(
                name="sk", type=dynamodb.AttributeType.STRING
            ),
            billing_mode=dynamodb.BillingMode.PAY_PER_REQUEST,
            removal_policy=RemovalPolicy.DESTROY,  # fine for a demo stack; drop for prod
        )

        # Bundling runs inside a Lambda-compatible Docker image so the
        # installed dependencies match the deployed Linux runtime, not
        # whatever OS you're running `cdk deploy` from. Only src/ and its
        # pip-installed dependencies end up in the deployed package -
        # .venv, tests/, and .git never get near the Lambda zip.
        runtime = _lambda.Runtime.PYTHON_3_12

        # Read from the deployer's own local environment at deploy time, never
        # hardcoded here. If it's unset, the Lambda simply falls back to the
        # deterministic heuristic path (see src/ai_verification.py) instead
        # of failing. This is the only place the key touches CDK, and it
        # never gets written into source, only passed through into the
        # Lambda's runtime config in AWS.
        lambda_env = {"INVOICE_TABLE_NAME": table.table_name}
        anthropic_key = os.environ.get("ANTHROPIC_API_KEY")
        if anthropic_key:
            lambda_env["ANTHROPIC_API_KEY"] = anthropic_key

        fn = _lambda.Function(
            self,
            "InvoiceGuardFn",
            runtime=runtime,
            handler="src.main.handler",
            code=_lambda.Code.from_asset(
                "..",
                bundling=BundlingOptions(
                    image=runtime.bundling_image,
                    command=[
                        "bash",
                        "-c",
                        " && ".join(
                            [
                                "pip install -r requirements-lambda.txt -t /asset-output",
                                "cp -r src /asset-output/",
                            ]
                        ),
                    ],
                ),
            ),
            timeout=Duration.seconds(30),
            memory_size=256,
            environment=lambda_env,
        )
        # Least-privilege: the function only gets read/write on its own table.
        table.grant_read_write_data(fn)

        api = apigwv2.HttpApi(
            self,
            "InvoiceGuardApi",
            default_integration=integrations.HttpLambdaIntegration(
                "InvoiceGuardIntegration", fn
            ),
        )

        CfnOutput(self, "ApiUrl", value=api.url or "")
        CfnOutput(self, "TableName", value=table.table_name)