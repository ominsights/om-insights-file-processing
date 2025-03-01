from aws_cdk import (
    Stack,
    aws_ec2 as ec2,
    CfnOutput
)
from constructs import Construct

class OmniInsightsVpcStack(Stack):

    def __init__(self, scope: Construct, construct_id: str, **kwargs) -> None:
        super().__init__(scope, construct_id, **kwargs)

        self.vpc = ec2.Vpc(
            self, "OmInsightsVPC",
            cidr="10.0.0.0/16",
            max_azs=2,
            subnet_configuration=[
                ec2.SubnetConfiguration(
                    name="PublicSubnet",
                    subnet_type=ec2.SubnetType.PUBLIC,
                    cidr_mask=24
                ),
                ec2.SubnetConfiguration(
                    name="PrivateSubnet",
                    subnet_type=ec2.SubnetType.PRIVATE_WITH_EGRESS,
                    cidr_mask=24
                )
            ],
            nat_gateways=1
        )

        CfnOutput(self, "VpcId",
                  value=self.vpc.vpc_id,
                  description="VPC ID for Omni Insights Platform")

        CfnOutput(self, "PublicSubnetIds",
                  value=",".join([subnet.subnet_id for subnet in self.vpc.public_subnets]),
                  description="Public Subnet IDs")

        CfnOutput(self, "PrivateSubnetIds",
                  value=",".join([subnet.subnet_id for subnet in self.vpc.private_subnets]),
                  description="Private Subnet IDs")